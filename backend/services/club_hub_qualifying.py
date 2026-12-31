"""Qualifying times from the club hub.

When this app is linked to a club hub, the hub owns the club's qualifying times (its Qualifying page: Counties,
Regionals and any meet leadership adds). They are read in here as confirmed standards sets, marked with the hub's
key, so the Meets pages, entry hints and the staff use the same times as the hub. The coach can attach one to a
meet; changing the times is done in the hub. The coach can still upload their own sets (for private swimmers, or a
meet the hub doesn't hold), next to the hub's. On its own, this app keeps its own sets exactly as before. Unlinked,
the hub's sets stay here as the coach's own.

Read when it matters: as qualifying times are listed (at most every couple of minutes) and in the daily backstop.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import club_hub
from backend.services.qualification_service import format_time, normalize_standard, recalculate_standard_set

FRESH_SECONDS = 120
ORGANISER = "Club hub"
_last: dict = {"clock": None, "error": None}
_reading = threading.Lock()


def _rules(meet: dict) -> dict:
    rules = {
        "age_as_of_date": f"{meet['year']}-12-31" if meet.get("year") else None,
        "qualification_window_start": meet.get("window_from"),
        "qualification_window_end": meet.get("window_to"),
        "entry_closing_date": meet.get("entry_deadline"),
        "source_url": meet.get("source") or None,
    }
    if meet.get("long_course_converted"):
        rules["long_course_conversions_accepted"] = True
        rules["conversion_method"] = "the club hub's long to short course conversion"
    return {key: value for key, value in rules.items() if value not in (None, "")}


def _standards(meet: dict) -> list[dict]:
    rows = []
    kind = meet.get("kind") or "qualifying"
    for event, by_gender in (meet.get("times") or {}).items():
        for gender, marks in (by_gender or {}).items():
            for column, mark in zip(meet.get("columns") or [], marks or []):
                if mark is None:
                    continue
                row = normalize_standard({
                    "event_name": event, "time": format_time(float(mark)), "gender": gender,
                    "age_label": column.get("label"), "age_min": column.get("age_min"), "age_max": column.get("age_max"),
                    "course": meet.get("course") or "SC", "standard_type": kind,
                })
                if row:
                    row["raw_data"] = {"hub_key": meet["key"], "event": event, "gender": gender, "column": column.get("label")}
                    rows.append(row)
    return rows


def _fingerprint(meet: dict) -> str:
    return hashlib.sha256(json.dumps(meet, sort_keys=True, default=str).encode()).hexdigest()


def _meet_for(db: DBSession, name: str) -> Optional[int]:
    """A meet here with the same name, to attach the times to."""
    found = db.query(models.Meet.id).filter(func.lower(models.Meet.name) == name.strip().lower()).all()
    return found[0][0] if len(found) == 1 else None


def bring_in(db: DBSession, meets: list[dict]) -> dict:
    """Make this app's hub sets match the hub's list: add, update when the hub's times change, remove when gone."""
    existing = {row.hub_key: row for row in db.query(models.QualificationStandardSet)
                .filter(models.QualificationStandardSet.hub_key.isnot(None)).all()}
    added = updated = removed = 0
    touched = []
    for meet in meets:
        key = str(meet.get("key") or "")
        if not key or not meet.get("name"):
            continue
        fingerprint = _fingerprint(meet)
        row = existing.pop(key, None)
        if row and row.source_sha256 == fingerprint:
            continue
        if not row:
            row = models.QualificationStandardSet(hub_key=key, organiser=ORGANISER, status="confirmed",
                                                  confirmed_at=func.now(), meet_id=_meet_for(db, meet["name"]))
            db.add(row)
            added += 1
        else:
            updated += 1
            for standard in list(row.standards):
                db.delete(standard)
        row.name = meet["name"]
        row.season_label = str(meet["year"]) if meet.get("year") else None
        row.rules = _rules(meet)
        row.source_sha256 = fingerprint
        row.source_filename = None
        row.extraction_model = None
        row.extraction_notes = []
        db.flush()
        for standard in _standards(meet):
            db.add(models.QualificationStandard(standard_set_id=row.id, **standard))
        touched.append(row)
    for row in existing.values():               # no longer on the hub's Qualifying page
        db.delete(row)
        removed += 1
    db.commit()
    for row in touched:
        recalculate_standard_set(row.id, db)
    return {"added": added, "updated": updated, "removed": removed}


def refresh(db: DBSession) -> dict:
    """Read the hub's qualifying times now. Raises club_hub.HubError if the hub can't be read."""
    data = club_hub._request("GET", "/api/app/qualifying")
    result = bring_in(db, data.get("meets") or [])
    _last.update(clock=time.monotonic(), error=None)
    return result


def check(db: DBSession) -> dict:
    """Read the hub's times if it matters: linked, and not read in the last couple of minutes. Never raises."""
    if not club_hub.in_use(db):
        return {"checked": False}
    if _last["clock"] is not None and time.monotonic() - _last["clock"] < FRESH_SECONDS:
        return {"checked": False}
    if not _reading.acquire(blocking=False):
        return {"checked": False}
    try:
        _last["clock"] = time.monotonic()
        return {"checked": True, **refresh(db)}
    except club_hub.HubError as exc:
        _last["error"] = str(exc)
        return {"checked": False, "error": str(exc)}
    finally:
        _reading.release()


def owned_by_hub(db: DBSession) -> bool:
    """Linked: the club's qualifying times come from the hub (the coach's own sets can sit next to them)."""
    return club_hub.in_use(db)
