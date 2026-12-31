from typing import Optional, Union
import base64
import difflib
import io
import re
from datetime import datetime, date as date_type, timedelta, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Body, UploadFile, File
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DBSession
from openpyxl import load_workbook

from backend.database import get_db
from backend import models
from backend.services import openai_service
from backend.services.event_normalizer import (
    canonicalize_event, event_gender, event_parts, sync_meet_session_events, upsert_meet_entry,
)
from backend.services.importer import SquadMatcher, parse_time_to_seconds
from backend.services.lanewatch import pair_races_quietly
from backend.services.qualification_service import recalculate_standard_set
from backend.services.meet_links import FAR_DAYS, SLACK_DAYS, tie_named_swims, untied_swims_near
from backend.services import relays as relay_svc
from backend.services import meet_days
from backend.services import club_hub, club_hub_meets, club_hub_results
from backend.services import meet_entry_rule
from backend.services.results_page import ResultsPageError, course_from_title, parse_results_pages
from backend.services.target_times import apply_meet_course, course_from_meet_name
from backend.services.entries_page import (
    EntriesPageError,
    page_text as entries_page_text,
    parse_gala_organiser_entries,
    schedule_from_sessions,
)

router = APIRouter()

LEVELS = ["club", "county", "regional", "national", "international"]


def licence_level(value) -> Optional[int]:
    """A Swim England meet licence level, 1-4, from 2, "2", "Level 2" or "L2"; else None."""
    found = re.search(r"[1-4]", str(value or ""))
    return int(found.group()) if found and len(re.findall(r"\d", str(value))) == 1 else None


class MeetCreate(BaseModel):
    name: str
    start_date: Optional[str] = Field(default=None, alias="date")
    end_date: Optional[str] = Field(default=None, alias="date_to")
    location: Optional[str] = None
    course: Optional[str] = None       # SCM / LCM
    level: Optional[str] = None        # club / county / regional / national / international
    licence_level: Optional[int] = None  # Swim England licence: 1-4
    warm_up_time: Optional[str] = None # "07:30"
    notes: Optional[str] = None
    entry_rule: Optional[str] = None   # open / qualifying / para / selected
    entry_note: Optional[str] = None

    class Config:
        populate_by_name = True


class MeetTargetCreate(BaseModel):
    swimmer_id: int
    events: list[str] = []
    priority: Optional[str] = None     # A / B / C
    target_times: Optional[dict] = None  # {"100 Freestyle": "52.50"}
    notes: Optional[str] = None


class MeetTargetUpdate(BaseModel):
    events: Optional[list[str]] = None
    priority: Optional[str] = None
    target_times: Optional[dict] = None
    notes: Optional[str] = None


class MeetSessionIn(BaseModel):
    name: str
    date: Optional[date_type] = None
    warm_up_time: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    order_index: int = 0
    events: list = Field(default_factory=list)
    notes: Optional[str] = None


class MeetImportRow(BaseModel):
    row_number: Optional[int] = None
    name: str
    date: date_type
    date_to: Optional[date_type] = None
    location: Optional[str] = None
    course: Optional[str] = None
    level: Optional[str] = None
    warm_up_time: Optional[str] = None
    notes: Optional[str] = None
    include: bool = True


class MeetImportConfirm(BaseModel):
    rows: list[MeetImportRow] = Field(default_factory=list)


_MEET_IMPORT_HEADERS = {
    "date": {"date start", "start date", "date from", "from"},
    "date_to": {"date end", "end date", "date to", "to"},
    "name": {"competition", "competition name", "gala", "gala name", "meet", "meet name"},
    "location": {"venue", "location", "pool"},
}


def _normalise_import_header(value) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(value or "").lower())).strip()


def _clean_import_text(value) -> Optional[str]:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    return cleaned or None


def _parse_import_date(value) -> Optional[date_type]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date_type):
        return value
    text = str(value).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _existing_meet_key(name: str, start_date: date_type) -> tuple[str, date_type]:
    return (re.sub(r"\s+", " ", name).strip().casefold(), start_date)


def _extract_meet_workbook(content: bytes, db: DBSession) -> dict:
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="The workbook could not be opened as an .xlsx file") from exc

    worksheet = workbook.active
    header_row = None
    columns = {}
    for row_number in range(1, min(worksheet.max_row, 20) + 1):
        found = {}
        for column_number in range(1, worksheet.max_column + 1):
            header = _normalise_import_header(worksheet.cell(row_number, column_number).value)
            for field, aliases in _MEET_IMPORT_HEADERS.items():
                if header in aliases:
                    found[field] = column_number
                    break
        if {"date", "name"}.issubset(found):
            header_row = row_number
            columns = found
            break

    if header_row is None:
        raise HTTPException(
            status_code=400,
            detail="Could not find the required Competition and Date Start columns",
        )

    existing = {
        _existing_meet_key(meet.name, meet.date): meet.id
        for meet in db.query(models.Meet).filter(models.Meet.date.is_not(None)).all()
    }
    upload_keys = set()
    rows = []
    for row_number in range(header_row + 1, worksheet.max_row + 1):
        raw_name = worksheet.cell(row_number, columns["name"]).value
        raw_start = worksheet.cell(row_number, columns["date"]).value
        raw_end = worksheet.cell(row_number, columns["date_to"]).value if columns.get("date_to") else None
        raw_location = worksheet.cell(row_number, columns["location"]).value if columns.get("location") else None

        if all(value in (None, "") for value in (raw_name, raw_start, raw_end, raw_location)):
            continue

        name = _clean_import_text(raw_name)
        start_date = _parse_import_date(raw_start)
        end_date = _parse_import_date(raw_end) if raw_end not in (None, "") else start_date
        location = _clean_import_text(raw_location)
        course = "SCM" if name and re.search(r"\(\s*25m\s*\)", name, re.IGNORECASE) else (
            "LCM" if name and re.search(r"\(\s*50m\s*\)", name, re.IGNORECASE) else None
        )
        errors = []
        warnings = []
        if not name:
            errors.append("Competition name is missing")
        if not start_date:
            errors.append("Start date is missing or invalid")
        if raw_end not in (None, "") and not end_date:
            errors.append("End date is invalid")
        if start_date and end_date and end_date < start_date:
            errors.append("End date is before the start date")

        duplicate_id = None
        if name and start_date:
            key = _existing_meet_key(name, start_date)
            duplicate_id = existing.get(key)
            if duplicate_id:
                warnings.append("Already exists and will be skipped")
            elif key in upload_keys:
                warnings.append("Repeated in this workbook and will be skipped")
            else:
                upload_keys.add(key)

        can_import = not errors and not warnings
        rows.append({
            "row_number": row_number,
            "name": name or "",
            "date": start_date.isoformat() if start_date else None,
            "date_to": end_date.isoformat() if end_date else None,
            "location": location,
            "course": course,
            "level": None,
            "warm_up_time": None,
            "notes": None,
            "can_import": can_import,
            "existing_meet_id": duplicate_id,
            "errors": errors,
            "warnings": warnings,
        })

    if not rows:
        raise HTTPException(status_code=400, detail="No competition rows were found below the headings")

    return {
        "filename": None,
        "sheet_name": worksheet.title,
        "rows": rows,
        "summary": {
            "total": len(rows),
            "ready": sum(1 for row in rows if row["can_import"]),
            "duplicates": sum(1 for row in rows if row["warnings"]),
            "invalid": sum(1 for row in rows if row["errors"]),
        },
    }


@router.get("")
def list_meets(include_hidden: bool = False, db: DBSession = Depends(get_db)):
    club_hub_meets.check(db)                  # linked: the club hub's calendar, read when it matters
    club_hub_results.check(db)                # and its results, in the background
    query = db.query(models.Meet)
    if not include_hidden:
        query = query.filter((models.Meet.hub_hidden.is_(None)) | (models.Meet.hub_hidden.is_(False)))
    return [_meet_summary(m, db) for m in query.order_by(models.Meet.date).all()]


@router.post("/{meet_id}/hide")
def hide_meet(meet_id: int, body: dict = Body(...), db: DBSession = Depends(get_db)):
    """A meet from the club hub's calendar that isn't for this coach's squads: hidden here, still in the hub."""
    meet = _get_or_404(meet_id, db)
    if not meet.hub_meet_id:
        raise HTTPException(status_code=409, detail="Only meets from the club hub are hidden. Delete your own instead.")
    meet.hub_hidden = bool(body.get("hidden", True))
    db.commit()
    return _meet_summary(meet, db)


@router.post("", status_code=201)
def create_meet(body: MeetCreate, db: DBSession = Depends(get_db)):
    data = body.model_dump(by_alias=True)
    # Parse date strings to date objects (by_alias already mapped start_date -> date, end_date -> date_to)
    if data.get('date'):
        data['date'] = datetime.fromisoformat(data['date']).date()
    if data.get('date_to'):
        data['date_to'] = datetime.fromisoformat(data['date_to']).date()
    data['licence_level'] = licence_level(data.get('licence_level'))
    try:
        data['entry_rule'] = meet_entry_rule.clean_rule(data.get('entry_rule'))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    data['entry_note'] = (data.get('entry_note') or '').strip() or None
    meet = models.Meet(**data)
    db.add(meet)
    db.commit()
    db.refresh(meet)
    return _meet_summary(meet, db)


@router.post("/import/excel")
async def preview_meet_excel(file: UploadFile = File(...), db: DBSession = Depends(get_db)):
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Please upload an .xlsx workbook")
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Workbook is too large (maximum 5 MB)")
    preview = _extract_meet_workbook(content, db)
    preview["filename"] = file.filename
    return preview


@router.post("/import/excel/confirm")
def confirm_meet_excel(body: MeetImportConfirm, db: DBSession = Depends(get_db)):
    created = []
    skipped = []
    seen = set()
    for row in body.rows:
        if not row.include:
            continue
        name = _clean_import_text(row.name)
        if not name:
            skipped.append({"row_number": row.row_number, "reason": "Competition name is missing"})
            continue
        end_date = row.date_to or row.date
        if end_date < row.date:
            skipped.append({"row_number": row.row_number, "reason": "End date is before the start date"})
            continue
        key = _existing_meet_key(name, row.date)
        same_day = db.query(models.Meet).filter(models.Meet.date == row.date).all()
        duplicate = next((meet for meet in same_day if _existing_meet_key(meet.name, meet.date) == key), None)
        if duplicate or key in seen:
            skipped.append({
                "row_number": row.row_number,
                "reason": "Already exists" if duplicate else "Repeated in import",
                "existing_meet_id": duplicate.id if duplicate else None,
            })
            continue
        seen.add(key)
        course = row.course.upper() if row.course and row.course.upper() in {"SCM", "LCM"} else None
        level = row.level.lower() if row.level and row.level.lower() in LEVELS else None
        meet = models.Meet(
            name=name,
            date=row.date,
            date_to=end_date,
            location=_clean_import_text(row.location),
            course=course,
            level=level,
            warm_up_time=_clean_import_text(row.warm_up_time),
            notes=_clean_import_text(row.notes),
        )
        db.add(meet)
        db.flush()
        created.append({"id": meet.id, "name": meet.name, "date": meet.date.isoformat()})
    db.commit()
    return {
        "created": created,
        "skipped": skipped,
        "created_count": len(created),
        "skipped_count": len(skipped),
    }


@router.get("/{meet_id}")
def get_meet(meet_id: int, db: DBSession = Depends(get_db)):
    meet = _get_or_404(meet_id, db)
    return _meet_detail(meet, db)


@router.put("/{meet_id}")
def update_meet(meet_id: int, body: dict = Body(...), db: DBSession = Depends(get_db)):
    meet = _get_or_404(meet_id, db)
    allowed = {"name", "date", "date_to", "location", "course", "level", "licence_level", "warm_up_time", "notes",
               "entry_rule", "entry_note"}
    locked = club_hub_meets.locked_fields(meet)
    if locked:
        # The hub owns these: a form sending them back unchanged is fine, a change is made in the hub.
        def same(field, value):
            if field in {"date", "date_to"}:
                return _parse_import_date(value) == getattr(meet, field)
            if field == "entry_rule":
                try:
                    return meet_entry_rule.clean_rule(value) == meet.entry_rule
                except ValueError:
                    return False
            return (value or None) == (getattr(meet, field) or None)
        changed = [field for field in locked & set(body) if not same(field, body[field])]
        if changed:
            raise HTTPException(status_code=409, detail=(
                "This meet comes from the club hub's calendar: its name, dates, venue, level and entry are changed "
                "there by leadership."))
    for k, v in body.items():
        if k not in allowed:
            continue
        if k == "licence_level":
            meet.licence_level = licence_level(v)
            continue
        if k == "entry_rule":
            try:
                meet.entry_rule = meet_entry_rule.clean_rule(v)
            except ValueError as e:
                raise HTTPException(status_code=422, detail=str(e))
            continue
        if k == "entry_note":
            meet.entry_note = (v or "").strip() or None
            continue
        if k == "course":
            v = (v or "").upper() or None
            if v not in (None, "SCM", "LCM"):
                raise HTTPException(status_code=422, detail="Course is SCM or LCM")
        # Dates arrive as ISO strings from the client and must be real dates.
        setattr(meet, k, _parse_import_date(v) if k in {"date", "date_to"} else v)
    if "course" in body:
        apply_meet_course(db, meet)   # the swims recorded at it follow the pool length
    db.commit()
    return _meet_detail(meet, db)


@router.delete("/{meet_id}", status_code=204)
def delete_meet(meet_id: int, db: DBSession = Depends(get_db)):
    meet = _get_or_404(meet_id, db)
    if club_hub.hub_copy(meet, "hub_meet_id"):
        raise HTTPException(status_code=409, detail="This meet is on the club hub's calendar. Hide it here if it isn't for your squads.")
    # The swims stay in each swimmer's history; they're just no longer tied to it.
    db.query(models.SwimTime).filter(models.SwimTime.meet_id == meet.id).update(
        {"meet_id": None}, synchronize_session=False)
    db.query(models.RelaySwim).filter(models.RelaySwim.meet_id == meet.id).update(
        {"meet_id": None}, synchronize_session=False)
    # A goal for this meet stays a goal, with the meet's date kept as its deadline.
    db.query(models.SwimmerTarget).filter(models.SwimmerTarget.meet_id == meet.id).update(
        {"meet_id": None}, synchronize_session=False)
    db.delete(meet)
    db.commit()


# ---------------------------------------------------------------------------
# Targets (swimmer assignments)
# ---------------------------------------------------------------------------

@router.post("/{meet_id}/targets", status_code=201)
def add_target(meet_id: int, body: MeetTargetCreate, db: DBSession = Depends(get_db)):
    _get_or_404(meet_id, db)
    # Upsert — if swimmer already assigned, update instead
    existing = db.query(models.MeetTarget).filter(
        models.MeetTarget.meet_id == meet_id,
        models.MeetTarget.swimmer_id == body.swimmer_id,
    ).first()
    if existing:
        if body.events is not None:
            existing.events = body.events
        if body.priority is not None:
            existing.priority = body.priority
        if body.target_times is not None:
            existing.target_times = body.target_times
        if body.notes is not None:
            existing.notes = body.notes
        _sync_target_entries(existing, db)
        db.commit()
        db.refresh(existing)
        return _target_out(existing, db)

    target = models.MeetTarget(meet_id=meet_id, **body.model_dump())
    db.add(target)
    db.flush()
    _sync_target_entries(target, db)
    db.commit()
    db.refresh(target)
    return _target_out(target, db)


@router.put("/{meet_id}/targets/{target_id}")
def update_target(meet_id: int, target_id: int, body: MeetTargetUpdate, db: DBSession = Depends(get_db)):
    target = db.query(models.MeetTarget).filter(
        models.MeetTarget.id == target_id,
        models.MeetTarget.meet_id == meet_id,
    ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Target not found")
    if body.events is not None:
        target.events = body.events
    if body.priority is not None:
        target.priority = body.priority
    if body.target_times is not None:
        target.target_times = body.target_times
    if body.notes is not None:
        target.notes = body.notes
    _sync_target_entries(target, db)
    db.commit()
    return _target_out(target, db)


@router.delete("/{meet_id}/targets/{target_id}", status_code=204)
def remove_target(meet_id: int, target_id: int, db: DBSession = Depends(get_db)):
    target = db.query(models.MeetTarget).filter(
        models.MeetTarget.id == target_id,
        models.MeetTarget.meet_id == meet_id,
    ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Target not found")
    db.query(models.MeetEntry).filter(
        models.MeetEntry.meet_id == meet_id,
        models.MeetEntry.swimmer_id == target.swimmer_id,
    ).delete()
    db.delete(target)
    db.commit()


# ---------------------------------------------------------------------------
# Persisted competition timetable
# ---------------------------------------------------------------------------

@router.get("/{meet_id}/day-sheet")
def get_day_sheet(meet_id: int, swimmer_id: Optional[int] = None, db: DBSession = Depends(get_db)):
    """The gala day by day with our swimmers' races in order, and any clashes."""
    from backend.services import gala_tools
    meet = _get_or_404(meet_id, db)
    sheet = gala_tools.day_sheet(meet, db, swimmer_id)
    sheet["clashes"] = gala_tools.clashes(meet, db, swimmer_id)["clashes"]
    return sheet


@router.get("/{meet_id}/timetable")
def get_timetable(meet_id: int, db: DBSession = Depends(get_db)):
    _get_or_404(meet_id, db)
    rows = db.query(models.MeetSession).filter(
        models.MeetSession.meet_id == meet_id,
    ).order_by(models.MeetSession.date, models.MeetSession.order_index, models.MeetSession.start_time).all()
    return [_session_out(row) for row in rows]


@router.post("/{meet_id}/timetable", status_code=201)
def create_timetable_session(meet_id: int, body: MeetSessionIn, db: DBSession = Depends(get_db)):
    _get_or_404(meet_id, db)
    row = models.MeetSession(meet_id=meet_id, **body.model_dump())
    db.add(row)
    db.flush()
    sync_meet_session_events(row, db)
    _cover_timetable(row.meet, db)
    db.commit()
    db.refresh(row)
    return _session_out(row)


@router.put("/{meet_id}/timetable/{session_id}")
def update_timetable_session(meet_id: int, session_id: int, body: MeetSessionIn, db: DBSession = Depends(get_db)):
    row = db.query(models.MeetSession).filter(
        models.MeetSession.id == session_id,
        models.MeetSession.meet_id == meet_id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Timetable session not found")
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    db.flush()
    sync_meet_session_events(row, db)
    _cover_timetable(row.meet, db)
    db.commit()
    db.refresh(row)
    return _session_out(row)


@router.delete("/{meet_id}/timetable/{session_id}", status_code=204)
def delete_timetable_session(meet_id: int, session_id: int, db: DBSession = Depends(get_db)):
    row = db.query(models.MeetSession).filter(
        models.MeetSession.id == session_id,
        models.MeetSession.meet_id == meet_id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Timetable session not found")
    event_ids = [event.id for event in row.normalized_events]
    if event_ids:
        db.query(models.MeetEntry).filter(models.MeetEntry.meet_event_id.in_(event_ids)).update(
            {"meet_event_id": None}, synchronize_session=False,
        )
    db.delete(row)
    db.commit()


@router.post("/{meet_id}/timetable/import")
def import_timetable(meet_id: int, body: dict = Body(...), db: DBSession = Depends(get_db)):
    """Replace or append timetable sessions from reviewed extraction output."""
    meet = _get_or_404(meet_id, db)
    sessions = body.get("sessions") or _sessions_from_extraction(body, meet)
    if not sessions:
        raise HTTPException(status_code=422, detail="No timetable sessions supplied")
    if body.get("replace", True):
        old_sessions = db.query(models.MeetSession).filter(models.MeetSession.meet_id == meet_id).all()
        old_event_ids = [event.id for session in old_sessions for event in session.normalized_events]
        if old_event_ids:
            db.query(models.MeetEntry).filter(models.MeetEntry.meet_event_id.in_(old_event_ids)).update(
                {"meet_event_id": None}, synchronize_session=False,
            )
        for old_session in old_sessions:
            db.delete(old_session)
        db.flush()
    created = []
    for index, item in enumerate(sessions):
        raw_date = item.get("date")
        parsed_date = None
        if raw_date and raw_date != "TBD":
            try:
                parsed_date = datetime.fromisoformat(str(raw_date)).date()
            except ValueError:
                parsed_date = None
        row = models.MeetSession(
            meet_id=meet_id,
            name=item.get("name") or (f"Session {index + 1}"),
            date=parsed_date,
            warm_up_time=item.get("warm_up_time"),
            start_time=item.get("start_time"),
            end_time=item.get("end_time"),
            order_index=item.get("order_index", index),
            events=_normalise_events(item.get("events") or []),
            notes=item.get("notes"),
        )
        db.add(row)
        db.flush()
        sync_meet_session_events(row, db)
        created.append(row)
    db.refresh(meet)
    _cover_timetable(meet, db)
    db.commit()
    return [_session_out(row) for row in created]


# ---------------------------------------------------------------------------
# Document extraction
# ---------------------------------------------------------------------------

@router.post("/{meet_id}/extract-schedule")
async def extract_schedule(
    meet_id: int,
    schedule_file: UploadFile = File(...),
    db: DBSession = Depends(get_db)
):
    """
    Extract events and dates from a meet schedule document.
    """
    meet = _get_or_404(meet_id, db)

    schedule_content = await schedule_file.read()
    mime_type = schedule_file.content_type or "application/pdf"

    # Build date context for the prompt
    date_context = ""
    if meet.date:
        date_context = f"The gala runs from {meet.date}"
        if meet.date_to and meet.date_to != meet.date:
            date_context += (
                f" to {meet.date_to}. It may race only on some of those days, for example over"
                " separate weekends with normal training in between: give every session the"
                " date the document gives it, and never spread sessions onto days it doesn't name"
            )
        date_context += "."

    if mime_type.startswith("image/"):
        schedule_data = openai_service.parse_schedule_image(schedule_content, mime_type, date_context)
    else:
        schedule_data = openai_service.parse_schedule_document(schedule_content, date_context)

    if not (schedule_data.get("sessions") or schedule_data.get("events")):
        raise HTTPException(status_code=422, detail=(
            "Couldn't read a timetable from that file. Try it again, or add the sessions by hand."))
    return {
        "events": schedule_data.get("events", []),
        "by_date": schedule_data.get("by_date", {}),
        "sessions": schedule_data.get("sessions", []),
        "meet_id": meet_id,
    }


@router.post("/{meet_id}/extract-entries")
async def extract_entries(
    meet_id: int,
    entries_file: UploadFile = File(...),
    db: DBSession = Depends(get_db)
):
    """
    Extract swimmer names and their registered events from an entries document.
    """
    meet = _get_or_404(meet_id, db)

    # Get all squad swimmers for cross-referencing
    swimmers = db.query(models.Swimmer).filter(models.Swimmer.status == 'active').all()
    swimmer_names = {s.name.lower(): s for s in swimmers}

    entries_content = await entries_file.read()
    mime_type = entries_file.content_type or "text/plain"
    filename = (entries_file.filename or "").lower()

    if mime_type.startswith("image/"):
        entries_data = openai_service.parse_entries_image(entries_content, mime_type)
    else:
        text_content = entries_content.decode('utf-8', errors='ignore')
        if "html" in mime_type or filename.endswith((".html", ".htm")):
            # A saved Gala Organiser page is read directly; any other page goes to the AI as text.
            try:
                return _gala_organiser_entries_response(parse_gala_organiser_entries(text_content), db, meet_id)
            except EntriesPageError:
                text_content = entries_page_text(text_content)[:60000]
        entries_data = openai_service.parse_entries_text(text_content)

    return _match_extracted_entries(entries_data, swimmer_names, meet_id)


class EntriesPasteIn(BaseModel):
    # What the coach copied from the entries page in their own browser. Gala
    # Organiser puts a "not a robot" check in front of servers, so the page
    # has to come from the coach's browser rather than being fetched here.
    html: Optional[str] = Field(default=None, max_length=10 * 1024 * 1024)
    text: Optional[str] = Field(default=None, max_length=2 * 1024 * 1024)


@router.post("/{meet_id}/extract-entries-paste")
def extract_entries_from_paste(meet_id: int, body: EntriesPasteIn, db: DBSession = Depends(get_db)):
    """Read entries pasted from a web page: Gala Organiser tables directly, anything else via AI."""
    _get_or_404(meet_id, db)
    if body.html:
        try:
            return _gala_organiser_entries_response(parse_gala_organiser_entries(body.html), db, meet_id)
        except EntriesPageError:
            pass
    text = (body.text or "").strip() or (entries_page_text(body.html) if body.html else "")
    if not text.strip():
        raise HTTPException(status_code=422, detail="Nothing was pasted — copy the entries page and paste it again")
    swimmers = db.query(models.Swimmer).filter(models.Swimmer.status == 'active').all()
    entries_data = openai_service.parse_entries_text(text[:60000])
    return _match_extracted_entries(entries_data, {s.name.lower(): s for s in swimmers}, meet_id)


def _gala_organiser_entries_response(parsed: dict, db: DBSession, meet_id: int) -> dict:
    """Match a parsed Gala Organiser entries page against the swimmers in the app."""
    swimmers = db.query(models.Swimmer).filter(models.Swimmer.active == True).all()
    by_id = {s.swimrankings_id: s for s in swimmers if s.swimrankings_id}
    by_name: dict[str, list] = {}
    for swimmer in swimmers:
        by_name.setdefault(" ".join(swimmer.name.lower().split()), []).append(swimmer)

    def find_swimmer(person: dict):
        if person["swimrankings_id"] and person["swimrankings_id"] in by_id:
            return by_id[person["swimrankings_id"]]
        first, surname = person["first_name"].lower(), person["surname"].lower()
        # Clubs sometimes type the names the wrong way round, so try both orders.
        for key in (f"{first} {surname}", f"{surname} {first}"):
            candidates = [
                s for s in by_name.get(" ".join(key.split()), [])
                if not s.swimrankings_id or not person["swimrankings_id"]
            ]
            if len(candidates) == 1:
                return candidates[0]
        return None

    matched_swimmers: dict[str, list] = {}
    entry_times: dict[str, dict] = {}
    details = []
    withdrawn = []
    other_swimmers = 0
    for person in parsed["swimmers"]:
        swimmer = find_swimmer(person)
        if swimmer is None:
            other_swimmers += 1
            continue
        accepted = [event for event in person["events"] if event["status"] == "accepted"]
        withdrawn.extend(
            {"name": swimmer.name, "event": event["event"], "status": event["status"]}
            for event in person["events"] if event["status"] != "accepted"
        )
        if not accepted:
            continue
        matched_swimmers.setdefault(swimmer.name, [])
        entry_times.setdefault(swimmer.name, {})
        for event in accepted:
            if event["event"] not in matched_swimmers[swimmer.name]:
                matched_swimmers[swimmer.name].append(event["event"])
            entry_times[swimmer.name][event["event"]] = event["entry_time"]
        details.append({
            "name": swimmer.name,
            "listed_as": person["name"],
            "club": person["club"],
            "events": accepted,
        })

    return {
        "source": "galaorganiser",
        "meet_title": parsed["meet_title"],
        "swimmers": matched_swimmers,
        "entry_times": entry_times,
        "details": sorted(details, key=lambda item: item["name"]),
        "withdrawn": withdrawn,
        "unmatched": [],
        "other_swimmers": other_swimmers,
        "schedule": schedule_from_sessions(parsed["sessions"]) if parsed["sessions"] else None,
        "meet_id": meet_id,
    }


def _match_extracted_entries(entries_data: dict, swimmer_names: dict, meet_id: int) -> dict:
    """Cross-reference AI-extracted names with the squad using fuzzy matching."""
    extracted_swimmers = {}
    unmatched = []

    for swimmer_entry in entries_data.get("swimmers", []):
        name = swimmer_entry.get("name", "").strip()
        events = swimmer_entry.get("events", [])

        if not name:
            continue

        name_lower = name.lower()
        best_match = None
        best_score = 0.6

        for squad_name, swimmer in swimmer_names.items():
            score = difflib.SequenceMatcher(None, name_lower, squad_name).ratio()
            if score > best_score:
                best_score = score
                best_match = swimmer.name

        if best_match:
            if best_match not in extracted_swimmers:
                extracted_swimmers[best_match] = []
            extracted_swimmers[best_match].extend(events)
        else:
            unmatched.append({"name": name, "events": events, "match_score": best_score})

    return {
        "swimmers": extracted_swimmers,
        "unmatched": unmatched,
        "meet_id": meet_id,
    }


@router.post("/{meet_id}/combine-extractions")
async def combine_extractions(
    meet_id: int,
    body: dict = Body(...),
    db: DBSession = Depends(get_db)
):
    """
    Combine schedule and entries extractions and optionally auto-assign swimmers.
    Expects: {
        "events": [...],
        "swimmers": {"name": [...events]},
        "auto_assign": bool
    }
    """
    meet = _get_or_404(meet_id, db)

    events = body.get("events", [])
    swimmers_to_assign = body.get("swimmers", {})
    auto_assign = body.get("auto_assign", False)
    entry_times = body.get("entry_times") or {}  # {"swimmer name": {"100 Freestyle": "1:02.45"}}

    result = {
        "events": events,
        "swimmers": swimmers_to_assign,
        "assigned": []
    }

    if auto_assign:
        swimmers = db.query(models.Swimmer).all()
        swimmer_map = {s.name: s for s in swimmers}

        for swimmer_name, events_list in swimmers_to_assign.items():
            if swimmer_name in swimmer_map:
                try:
                    # Create or update meet target
                    existing = db.query(models.MeetTarget).filter(
                        models.MeetTarget.meet_id == meet_id,
                        models.MeetTarget.swimmer_id == swimmer_map[swimmer_name].id,
                    ).first()

                    if existing:
                        existing.events = list(set(existing.events or []) | set(events_list))
                        _sync_target_entries(existing, db, source="document")
                    else:
                        target = models.MeetTarget(
                            meet_id=meet_id,
                            swimmer_id=swimmer_map[swimmer_name].id,
                            events=events_list,
                            priority="B"
                        )
                        db.add(target)
                        db.flush()
                        _sync_target_entries(target, db, source="document")

                    times_for_swimmer = {
                        canonicalize_event(event): time
                        for event, time in (entry_times.get(swimmer_name) or {}).items() if time
                    }
                    if times_for_swimmer:
                        db.flush()
                        for entry in db.query(models.MeetEntry).filter(
                            models.MeetEntry.meet_id == meet_id,
                            models.MeetEntry.swimmer_id == swimmer_map[swimmer_name].id,
                        ).all():
                            if entry.canonical_event in times_for_swimmer:
                                entry.entry_time = times_for_swimmer[entry.canonical_event]

                    result["assigned"].append(swimmer_name)
                except Exception as e:
                    pass

        db.commit()

    return result


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------

class MeetResultRow(BaseModel):
    swimmer_id: int
    event: str
    time: Optional[str] = None          # "1:02.45" / "62.45" — blank clears the result
    round: Optional[str] = None         # Heat / Final / Semi
    date: Optional[str] = None          # defaults to the meet start date


class MeetResultsSubmit(BaseModel):
    results: list[MeetResultRow]
    course: Optional[str] = None        # SCM / LCM, for a gala that doesn't have one yet


@router.get("/{meet_id}/results")
def get_meet_results(meet_id: int, db: DBSession = Depends(get_db)):
    """Every swim expected at this meet, pre-filled with any result already recorded."""
    meet = _get_or_404(meet_id, db)
    recorded = db.query(models.SwimTime).filter(models.SwimTime.meet_id == meet.id).all()
    recorded_by_key = {
        (row.swimmer_id, canonicalize_event(row.event), row.round or ""): row
        for row in recorded
    }

    swimmer_ids = {row.swimmer_id for row in recorded}
    entries = db.query(models.MeetEntry).filter(models.MeetEntry.meet_id == meet.id).all()
    targets = db.query(models.MeetTarget).filter(models.MeetTarget.meet_id == meet.id).all()
    swimmer_ids |= {entry.swimmer_id for entry in entries}
    swimmer_ids |= {target.swimmer_id for target in targets}
    swimmers = {
        row.id: row for row in
        db.query(models.Swimmer).filter(models.Swimmer.id.in_(swimmer_ids)).all()
    } if swimmer_ids else {}

    # Expected swims come from explicit entries first, then any target events
    # that were never turned into entries.
    expected: dict[tuple[int, str], dict] = {}
    for entry in entries:
        key = (entry.swimmer_id, entry.canonical_event)
        expected.setdefault(key, {
            "swimmer_id": entry.swimmer_id,
            "event": entry.event_name,
            "canonical_event": entry.canonical_event,
            "entry_time": entry.entry_time,
            "target_time": entry.target_time,
        })
    for target in targets:
        for event in target.events or []:
            key = (target.swimmer_id, canonicalize_event(event))
            expected.setdefault(key, {
                "swimmer_id": target.swimmer_id,
                "event": event,
                "canonical_event": canonicalize_event(event),
                "entry_time": None,
                "target_time": (target.target_times or {}).get(event),
            })

    timetable = _timetable_days(meet, db)

    def dates(swimmer, canonical, result):
        day = _timetable_day(timetable, canonical, swimmer.gender, result.round if result else None)
        return {
            "date": result.date.isoformat() if result and result.date else None,
            "timetable_date": day.isoformat() if day else None,
        }

    rows = []
    for (swimmer_id, canonical), row in expected.items():
        swimmer = swimmers.get(swimmer_id)
        if not swimmer:
            continue
        # A time typed in without a round first, else the first published round
        # (a heat); any further rounds (finals) are listed after.
        result = recorded_by_key.pop((swimmer_id, canonical, ""), None)
        if result is None:
            round_key = next(
                (key for key in recorded_by_key if key[0] == swimmer_id and key[1] == canonical), None,
            )
            result = recorded_by_key.pop(round_key) if round_key else None
        rows.append({
            **row,
            "swimmer_name": swimmer.name,
            "squad": swimmer.squad,
            "round": result.round if result else None,
            "recorded_time": _time_display(result.time_seconds) if result else None,
            "recorded_time_id": result.id if result else None,
            "lanewatch_log_id": _lanewatch_race(result),
            "unexpected": False,
            **dates(swimmer, canonical, result),
        })

    # Results recorded against swims that were never entered — keep them visible
    # so a correction is possible rather than silently orphaned.
    for (swimmer_id, canonical, round_name), result in recorded_by_key.items():
        swimmer = swimmers.get(swimmer_id)
        if not swimmer:
            continue
        rows.append({
            "swimmer_id": swimmer_id,
            "swimmer_name": swimmer.name,
            "squad": swimmer.squad,
            "event": result.event,
            "canonical_event": canonical,
            "entry_time": None,
            "target_time": None,
            "round": result.round,
            "recorded_time": _time_display(result.time_seconds),
            "recorded_time_id": result.id,
            "lanewatch_log_id": _lanewatch_race(result),
            "unexpected": True,
            **dates(swimmer, canonical, result),
        })

    rows.sort(key=lambda row: (row["swimmer_name"] or "", row["event"] or ""))
    return {
        "meet": _meet_summary(meet, db),
        "rows": rows,
        "recorded_count": sum(1 for row in rows if row["recorded_time"]),
        "pasted_count": sum(1 for row in recorded if row.source == "results_page"),
        "days": _gala_days(meet),
    }


@router.post("/{meet_id}/results")
def save_meet_results(meet_id: int, body: MeetResultsSubmit, db: DBSession = Depends(get_db)):
    """Record race times against this meet and into each swimmer's times history."""
    meet = _get_or_404(meet_id, db)
    if not meet.course:
        # Without a pool length the times join no event history and every one looks like a PB
        course = (body.course or course_from_meet_name(meet.name) or "").upper()
        if course not in ("SCM", "LCM") and any((row.time or "").strip() for row in body.results):
            raise HTTPException(status_code=400, detail="Was this gala short course or long course? Choose one, then save.")
        if course in ("SCM", "LCM"):
            meet.course = course
            apply_meet_course(db, meet)
    timetable = _timetable_days(meet, db)
    saved, cleared, errors = 0, 0, []

    for row in body.results:
        swimmer = db.query(models.Swimmer).filter(models.Swimmer.id == row.swimmer_id).first()
        if not swimmer:
            errors.append(f"Swimmer {row.swimmer_id} not found")
            continue

        canonical = canonicalize_event(row.event)
        existing = next(
            (item for item in db.query(models.SwimTime).filter(
                models.SwimTime.meet_id == meet.id,
                models.SwimTime.swimmer_id == row.swimmer_id,
            ).all()
             if canonicalize_event(item.event) == canonical
             and (item.round or "") == (row.round or "")),
            None,
        )

        raw_time = (row.time or "").strip()
        if not raw_time:
            if existing:
                db.delete(existing)
                cleared += 1
            continue

        seconds = parse_time_to_seconds(raw_time)
        if seconds is None or seconds <= 0:
            errors.append(f"{swimmer.name} - {row.event}: could not read the time '{raw_time}'")
            continue

        # A day chosen on the form wins; a saved result otherwise keeps its own
        # day; a new one takes the timetable's day for the event, else day one.
        swim_date = (
            _parse_import_date(row.date)
            or (existing.date if existing else None)
            or _timetable_day(timetable, canonical, swimmer.gender, row.round)
            or meet.date
        )
        distance, stroke = event_parts(row.event)
        event_base = canonical.title()
        event_label = f"{event_base} {meet.course}" if meet.course else event_base

        if existing:
            existing.time_seconds = seconds
            existing.date = swim_date
            existing.event = event_label
            existing.stroke = stroke.title() if stroke else None
            existing.distance = distance
            existing.course = meet.course
            existing.venue = meet.location
            existing.level = meet.level
            existing.meet = meet.name
        else:
            db.add(models.SwimTime(
                swimmer_id=row.swimmer_id,
                event=event_label,
                stroke=stroke.title() if stroke else None,
                course=meet.course,
                distance=distance,
                time_seconds=seconds,
                date=swim_date,
                meet=meet.name,
                venue=meet.location,
                level=meet.level,
                round=row.round or None,
                source="meet_results",
                meet_id=meet.id,
            ))
        saved += 1

    db.commit()
    return {"saved": saved, "cleared": cleared, "errors": errors, **get_meet_results(meet_id, db)}


class RelayLegIn(BaseModel):
    leg: int
    swimmer_id: int
    time: str = Field(..., max_length=20)
    splits: Optional[str] = Field(default=None, max_length=200)   # "14.20, 30.10"


class RelayTeamIn(BaseModel):
    relay_event: str                  # "4x50 Medley"
    team: Optional[str] = Field(default=None, max_length=40)
    team_time: Optional[str] = Field(default=None, max_length=20)
    relay_group: Optional[str] = Field(default=None, max_length=64)   # set to replace a saved team
    legs: list[RelayLegIn] = Field(..., min_length=1, max_length=4)


@router.get("/{meet_id}/relays")
def get_relays(meet_id: int, db: DBSession = Depends(get_db)):
    """This gala's relay teams and legs. Never counted as individual swims."""
    return relay_svc.meet_relays(db, _get_or_404(meet_id, db))


@router.post("/{meet_id}/relays")
def save_relay(meet_id: int, body: RelayTeamIn, db: DBSession = Depends(get_db)):
    meet = _get_or_404(meet_id, db)
    try:
        relay_svc.save_relay_team(db, meet, body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return relay_svc.meet_relays(db, meet)


@router.delete("/{meet_id}/relays/{relay_group}")
def delete_relay(meet_id: int, relay_group: str, db: DBSession = Depends(get_db)):
    meet = _get_or_404(meet_id, db)
    if not relay_svc.delete_relay_team(db, meet, relay_group):
        raise HTTPException(status_code=404, detail="Relay team not found")
    return relay_svc.meet_relays(db, meet)


class TieSwimsIn(BaseModel):
    # What the results file called the gala; "" for swims it gave no gala name.
    results_names: list[str] = Field(..., min_length=1, max_length=20)
    far: bool = False                    # looked further away: the swims' dates were wrong


@router.get("/{meet_id}/results/untied")
def untied_swims(meet_id: int, far: bool = False, db: DBSession = Depends(get_db)):
    """Swims already in the app from around this gala's dates that aren't tied
    to any gala, grouped by what the results file called the gala. far looks
    two months either side, for a file whose dates are wrong."""
    meet = _get_or_404(meet_id, db)
    if not meet.date:
        raise HTTPException(status_code=400, detail="Set the gala's date first.")
    return {"groups": untied_swims_near(db, meet, FAR_DAYS if far else SLACK_DAYS), "far": far}


@router.post("/{meet_id}/results/tie")
def tie_swims(meet_id: int, body: TieSwimsIn, db: DBSession = Depends(get_db)):
    """Add the chosen groups of swims to this gala, and remember the names.
    Swims dated well away from the gala move onto its days."""
    meet = _get_or_404(meet_id, db)
    timetable = _timetable_days(meet, db)
    genders = {}

    def day_for(swim):
        if swim.swimmer_id not in genders:
            swimmer = db.query(models.Swimmer).filter(models.Swimmer.id == swim.swimmer_id).first()
            genders[swim.swimmer_id] = swimmer.gender if swimmer else None
        return _timetable_day(timetable, canonicalize_event(swim.event or ""), genders[swim.swimmer_id], swim.round)

    try:
        tied = tie_named_swims(db, meet, body.results_names,
                               FAR_DAYS if body.far else SLACK_DAYS, day_for)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"tied": tied, **get_meet_results(meet_id, db)}


class PastedPage(BaseModel):
    html: Optional[str] = None
    text: Optional[str] = None


class ResultsPasteIn(BaseModel):
    pages: list[PastedPage]
    course: Optional[str] = None        # SCM / LCM, when the gala doesn't say


@router.post("/{meet_id}/results/paste")
def import_pasted_results(meet_id: int, body: ResultsPasteIn, background: BackgroundTasks,
                          db: DBSession = Depends(get_db)):
    """
    Add this gala's results from pasted swimmingresults.org "results by club"
    pages. Only swimmers already in the app are kept, and swims the app already
    has (typed in, or from any import, whatever the gala was called) are skipped.
    """
    meet = _get_or_404(meet_id, db)
    try:
        parsed = parse_results_pages([page.model_dump() for page in body.pages])
    except ResultsPageError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    titles = parsed["titles"]
    if len(titles) > 1:
        raise HTTPException(
            status_code=400,
            detail="These pages are from more than one meet (" + "; ".join(titles) + "). "
                   "Paste each meet's results into its own gala.",
        )
    if not meet.date:
        raise HTTPException(status_code=400, detail="Set the gala's date first: the results page doesn't show it.")
    course = (body.course or meet.course or (course_from_title(titles[0]) if titles else None) or "").upper()
    if course not in ("SCM", "LCM"):
        raise HTTPException(status_code=400, detail="Was this gala short course or long course? Choose one and read again.")
    if not meet.course:
        meet.course = course

    swimmers = db.query(models.Swimmer).all()
    matcher = SquadMatcher(swimmers)
    matched = [(swim, matcher.find(swim["member"], swim["name"])) for swim in parsed["swims"]]
    matched = [(swim, swimmer) for swim, swimmer in matched if swimmer is not None]
    if not matched:
        raise HTTPException(
            status_code=400,
            detail="None of the swimmers on this page are in the app. Check it's your club's page, "
                   "and that the swimmers have their Swim England / swimrankings number saved.",
        )
    matcher.link_ids(swimmers)

    # The page has no dates, so a swim counts as one the app already has when
    # it's the same swimmer, event, course and time during this gala's days.
    first_day = meet.date
    last_day = meet.date_to or (meet.date + timedelta(days=3))
    swimmer_ids = {swimmer.id for _, swimmer in matched}
    existing = db.query(models.SwimTime).filter(models.SwimTime.swimmer_id.in_(swimmer_ids)).all()
    existing = [
        row for row in existing
        if row.meet_id == meet.id or (row.date and first_day <= row.date <= last_day)
    ]

    def same_swim(row, swimmer_id, canonical):
        return (row.swimmer_id == swimmer_id
                and canonicalize_event(row.event) == canonical
                and (row.course or course) == course)

    timetable = _timetable_days(meet, db)
    added = already = corrected = 0
    for swim, swimmer in matched:
        canonical = canonicalize_event(swim["event"])
        seconds = round(swim["seconds"], 2)
        candidates = [row for row in existing if same_swim(row, swimmer.id, canonical)]
        twin = next((row for row in candidates if round(row.time_seconds or 0, 2) == seconds), None)
        if twin:
            if twin.meet_id is None:
                twin.meet_id = meet.id
            if twin.wa_points is None and swim["wa_points"]:
                twin.wa_points = swim["wa_points"]
            already += 1
            continue
        # The same race typed in on this gala with a different time: the
        # published result wins.
        typed = next(
            (row for row in candidates
             if row.meet_id == meet.id and (row.round or "") == (swim["round"] or "")),
            None,
        )
        if typed:
            typed.time_seconds = seconds
            typed.wa_points = swim["wa_points"]
            corrected += 1
            continue
        distance, stroke = event_parts(swim["event"])
        row = models.SwimTime(
            swimmer_id=swimmer.id,
            event=f"{canonical.title()} {course}",
            stroke=stroke.title() if stroke else None,
            course=course,
            distance=distance,
            time_seconds=seconds,
            wa_points=swim["wa_points"],
            # The page has no dates: the timetable's day for the event, else day one.
            date=_timetable_day(timetable, canonical, swimmer.gender, swim["round"]) or meet.date,
            meet=meet.name,
            venue=meet.location,
            level=meet.level,
            round=swim["round"],
            source="results_page",
            meet_id=meet.id,
        )
        db.add(row)
        existing.append(row)
        added += 1

    db.commit()
    relay_svc.move_relays_out(db)   # a relay lead-off on the page is not an individual swim
    # The gala's swims may be races already analysed in LaneWatch.
    background.add_task(pair_races_quietly, sorted(swimmer_ids))
    return {
        "meet_title": titles[0] if titles else None,
        "course": course,
        "swimmers_matched": len(swimmer_ids),
        "times_added": added,
        "already_in_app": already,
        "times_corrected": corrected,
        "not_timed": parsed["not_timed"],
        "swimmers_not_in_app": sorted(matcher.not_in_app),
        "swimrankings_ids_linked": len(matcher.ids_to_link),
        **get_meet_results(meet_id, db),
    }


@router.delete("/{meet_id}/results/pasted")
def remove_pasted_results(meet_id: int, db: DBSession = Depends(get_db)):
    """
    Take off this gala every swim that a pasted results page added, for when
    the page was pasted into the wrong gala. Times typed in, or from a results
    file, stay.
    """
    meet = _get_or_404(meet_id, db)
    pasted = db.query(models.SwimTime).filter(
        models.SwimTime.meet_id == meet.id,
        models.SwimTime.source == "results_page",
    ).all()
    ids = [row.id for row in pasted]
    if ids:
        # A qualification check may name one of these as its best time.
        db.query(models.QualificationAssessment).filter(
            models.QualificationAssessment.best_time_id.in_(ids),
        ).update({models.QualificationAssessment.best_time_id: None}, synchronize_session=False)
        for row in pasted:
            db.delete(row)
        db.commit()
        for standard_set in db.query(models.QualificationStandardSet).filter(
            models.QualificationStandardSet.status == "confirmed",
        ).all():
            recalculate_standard_set(standard_set.id, db)
    return {"removed": len(ids), **get_meet_results(meet_id, db)}


@router.post("/{meet_id}/dismiss-results-prompt")
def dismiss_results_prompt(meet_id: int, db: DBSession = Depends(get_db)):
    """Hide this meet's 'add results' prompt from Today without recording anything."""
    meet = _get_or_404(meet_id, db)
    meet.results_prompt_dismissed_at = datetime.now(timezone.utc)
    db.commit()
    return {"dismissed": True, "meet_id": meet.id}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _lanewatch_race(result) -> Optional[str]:
    """The LaneWatch race a recorded result is paired with, if any."""
    if result is not None and result.lanewatch_paired_by in ("auto", "coach"):
        return result.lanewatch_log_id
    return None


def _gender_letter(event: models.MeetEvent) -> Optional[str]:
    """'F' or 'M' for a girls' or boys' event (from its gender or its name,
    so "Open/Male" is the boys'); None for open, mixed or unknown."""
    gender = event_gender(event)
    return gender if gender in ("F", "M") else None


def _timetable_days(meet: models.Meet, db: DBSession) -> list:
    """(canonical event, gender letter, round letter, day) for every event on
    the gala's timetable whose session has a date."""
    rows = db.query(models.MeetEvent, models.MeetSession.date).join(
        models.MeetSession, models.MeetEvent.meet_session_id == models.MeetSession.id,
    ).filter(models.MeetEvent.meet_id == meet.id, models.MeetSession.date.isnot(None)).all()
    return [
        (event.canonical_event, _gender_letter(event), (event.round or "")[:1].upper(), day)
        for event, day in rows
    ]


def _timetable_day(days: list, canonical: str, gender: Optional[str], round_name: Optional[str]):
    """The day the timetable swam this event, when it says so plainly; else None."""
    found = [(g, r, day) for c, g, r, day in days if c == canonical and (not g or not gender or g == gender)]
    round_letter = (round_name or "")[:1].upper()
    if round_letter and any(r for _, r, _ in found):
        same_round = [item for item in found if item[1] == round_letter]
        found = same_round or found
    dates = {day for _, _, day in found}
    return dates.pop() if len(dates) == 1 else None


def _gala_days(meet: models.Meet) -> list:
    """The days the gala races (a gala over separate weekends skips the days between)."""
    return [day.isoformat() for day in meet_days.race_days(meet)]


def _cover_timetable(meet: Optional[models.Meet], db: DBSession) -> None:
    """Widen the meet's start and end to take in every timetabled day, so a
    gala whose later weekends were only in the schedule still counts as
    running until its last one. Never narrows what the coach typed."""
    if not meet:
        return
    db.flush()
    days = [s.date for s in db.query(models.MeetSession).filter(
        models.MeetSession.meet_id == meet.id, models.MeetSession.date.isnot(None)).all()]
    if not days:
        return
    first, last = min(days), max(days)
    if not meet.date or first < meet.date:
        meet.date = first
    end = meet.date_to or meet.date
    if last > end:
        meet.date_to = last


def _get_or_404(meet_id: int, db: DBSession) -> models.Meet:
    meet = db.query(models.Meet).filter(models.Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(status_code=404, detail="Meet not found")
    return meet


def _time_display(seconds: Optional[float]) -> Optional[str]:
    """Render stored seconds the way a coach reads a race time."""
    if seconds is None:
        return None
    minutes = int(seconds // 60)
    remainder = seconds % 60
    return f"{minutes}:{remainder:05.2f}" if minutes else f"{remainder:.2f}"


def _meet_summary(m: models.Meet, db: DBSession) -> dict:
    count = db.query(models.MeetTarget).filter(models.MeetTarget.meet_id == m.id).count()
    return {
        "id": m.id,
        "name": m.name,
        "date": m.date,
        "date_to": m.date_to,
        "location": m.location,
        "course": m.course,
        "level": m.level,
        "licence_level": m.licence_level,
        "entry_rule": m.entry_rule or "open",
        "entry_rule_label": meet_entry_rule.rule_label(m),
        "entry_note": m.entry_note,
        "swimmer_count": count,
        "timetable_session_count": db.query(models.MeetSession).filter(models.MeetSession.meet_id == m.id).count(),
        # A gala over separate weekends: each weekend, so pages can show
        # "Weekend 1 · Weekend 2" rather than one long run of days.
        "parts": meet_days.parts_out(m),
        "from_hub": club_hub.hub_copy(m, "hub_meet_id"),
        "hub_hidden": bool(m.hub_hidden),
    }


def _meet_detail(m: models.Meet, db: DBSession) -> dict:
    targets = db.query(models.MeetTarget).filter(models.MeetTarget.meet_id == m.id).all()
    # who can enter, for every active swimmer and everyone already down for it
    ids = {t.swimmer_id for t in targets}
    people = db.query(models.Swimmer).filter(
        (models.Swimmer.active == True) | (models.Swimmer.id.in_(ids))).all()  # noqa: E712
    can_enter = meet_entry_rule.check(m, people, db)
    return {
        **_meet_summary(m, db),
        "warm_up_time": m.warm_up_time,
        "notes": m.notes,
        "eligibility": {str(k): v for k, v in can_enter.items()},
        "targets": [_target_out(t, db) for t in targets],
        "timetable": [_session_out(s) for s in sorted(
            m.timetable_sessions, key=lambda s: (s.date or date_type.max, s.order_index or 0))],
    }


def _target_out(t: models.MeetTarget, db: DBSession) -> dict:
    swimmer = db.query(models.Swimmer).filter(models.Swimmer.id == t.swimmer_id).first()
    entries = db.query(models.MeetEntry).filter(
        models.MeetEntry.meet_id == t.meet_id,
        models.MeetEntry.swimmer_id == t.swimmer_id,
    ).all()
    gala_parts = meet_days.parts(t.meet) if t.meet else []

    def session_of(entry):
        return entry.meet_event.meet_session if entry.meet_event and entry.meet_event.meet_session else None
    return {
        "id": t.id,
        "swimmer_id": t.swimmer_id,
        "swimmer_name": swimmer.name if swimmer else None,
        "squad": swimmer.squad if swimmer else None,
        "events": t.events or [],
        "priority": t.priority,
        "target_times": t.target_times or {},
        "notes": t.notes,
        "scheduled_entries": [{
            "id": entry.id, "event": entry.event_name, "canonical_event": entry.canonical_event,
            "target_time": entry.target_time, "entry_time": entry.entry_time,
            "timetable_linked": bool(entry.meet_event_id),
            "session": session_of(entry).name if session_of(entry) else None,
            "date": session_of(entry).date.isoformat() if session_of(entry) and session_of(entry).date else None,
            "part": meet_days.part_label(t.meet, session_of(entry).date, gala_parts) if session_of(entry) else None,
            "scheduled_time": entry.meet_event.scheduled_time if entry.meet_event else None,
        } for entry in entries],
    }


def _sync_target_entries(target: models.MeetTarget, db: DBSession, source: str = "manual") -> None:
    desired = {canonicalize_event(event) for event in (target.events or [])}
    existing = db.query(models.MeetEntry).filter(
        models.MeetEntry.meet_id == target.meet_id,
        models.MeetEntry.swimmer_id == target.swimmer_id,
    ).all()
    for entry in existing:
        if entry.canonical_event not in desired:
            db.delete(entry)
    for event in target.events or []:
        upsert_meet_entry(
            target.meet_id, target.swimmer_id, event, db,
            priority=target.priority, target_time=(target.target_times or {}).get(event), source=source,
        )


def _normalise_events(events: list) -> list:
    return [event if isinstance(event, dict) else {"name": str(event)} for event in events]


def _sessions_from_extraction(body: dict, meet: models.Meet) -> list:
    result = []
    for index, (day, events) in enumerate((body.get("by_date") or {}).items()):
        parsed_day = None
        if day != "TBD":
            try:
                parsed_day = datetime.fromisoformat(day).date()
            except ValueError:
                parsed_day = None
        label = parsed_day.strftime("%A %d %B") if parsed_day else f"Competition session {index + 1}"
        result.append({
            "name": label,
            "date": parsed_day.isoformat() if parsed_day else None,
            "order_index": index,
            "events": events,
        })
    if not result and body.get("events"):
        result.append({
            "name": "Competition session",
            "date": meet.date.isoformat() if meet.date else None,
            "order_index": 0,
            "events": body["events"],
        })
    return result


def _session_out(row: models.MeetSession) -> dict:
    return {
        "id": row.id,
        "meet_id": row.meet_id,
        "name": row.name,
        "date": row.date.isoformat() if row.date else None,
        "warm_up_time": row.warm_up_time,
        "start_time": row.start_time,
        "end_time": row.end_time,
        "order_index": row.order_index,
        "events": row.events or [],
        "notes": row.notes,
    }
