"""A swimmer's whole season day by day: pool sessions, land training and the galas they are in.

Feeds the scrollable season chart (frontend/src/components/SeasonAttendance.jsx). Pool marks come from the register
the same way the attendance percentages do: a session counts when its register was taken, cancelled ones never do, a
session someone else took or an extra one is only shown when the swimmer was In, and an absence while excused (holiday,
exams, injury, a gala) is shown as excused rather than missed.

Land training is passed in, so the caller decides whose copy it is: only what the swimmer agreed to share when it is
the coach looking.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services.availability import availability_ranges, counts_on_register, is_excused

PRIORITY_ORDER = {"A": 0, "B": 1, "C": 2}


def part_of(start_time) -> str:
    """am / pm from a "HH:MM" start. No usable time is counted as pm: most sessions that lack one are evenings."""
    try:
        return "am" if int(str(start_time).split(":")[0]) < 12 else "pm"
    except (ValueError, IndexError):
        return "pm"


def land_part(part) -> Optional[str]:
    """Land logs carry am / pm / eve, or nothing. Evening is shown with pm; nothing stays nothing."""
    if part == "am":
        return "am"
    if part in ("pm", "eve"):
        return "pm"
    return None


def season_range(db: DBSession, on: date) -> tuple[date, date, Optional[str]]:
    """The current season's dates, or the year up to today when none is set up."""
    season = db.query(models.Season).filter(models.Season.is_current.is_(True)).order_by(
        models.Season.date_from.desc()).first()
    if season:
        return season.date_from, season.date_to, season.name
    return on - timedelta(days=365), on, None


def meets_for(db: DBSession, swimmer_id: int, start: date, end: date, own_plans: Optional[dict] = None) -> list:
    """Galas in range the swimmer is targeted for or entered in, with their grade (A / B / C, or none).
    The grade is the coach's target for them, else the best of their entries' grades.

    `own_plans` is for the swimmer's own view ({meet_id: {going, priority}}, as the galas they put themselves down
    for): a gala they are going to is shown even with no entry yet, and the grade they gave it is the one shown."""
    grade: dict = {}
    for meet_id, priority in db.query(models.MeetTarget.meet_id, models.MeetTarget.priority).filter(
            models.MeetTarget.swimmer_id == swimmer_id).all():
        grade[meet_id] = priority if priority in PRIORITY_ORDER else grade.get(meet_id)
    from_entries: dict = {}
    for meet_id, priority in db.query(models.MeetEntry.meet_id, models.MeetEntry.priority).filter(
            models.MeetEntry.swimmer_id == swimmer_id, models.MeetEntry.status != "withdrawn").all():
        grade.setdefault(meet_id, None)
        if priority in PRIORITY_ORDER and (from_entries.get(meet_id) is None
                                           or PRIORITY_ORDER[priority] < PRIORITY_ORDER[from_entries[meet_id]]):
            from_entries[meet_id] = priority
    own_plans = own_plans or {}
    for meet_id, plan in own_plans.items():
        if plan.get("going"):
            grade.setdefault(meet_id, None)
    if not grade:
        return []
    out = []
    for meet in db.query(models.Meet).filter(models.Meet.id.in_(list(grade))).all():
        if not meet.date or meet.hub_hidden:
            continue
        last = meet.date_to or meet.date
        if last < start or meet.date > end:
            continue
        out.append({"id": meet.id, "name": meet.name, "date": meet.date.isoformat(), "date_to": last.isoformat(),
                    "priority": ((own_plans.get(meet.id) or {}).get("priority") if (own_plans.get(meet.id) or {}).get("priority") in PRIORITY_ORDER else None)
                    or grade.get(meet.id) or from_entries.get(meet.id), "level": meet.level})
    return sorted(out, key=lambda m: (m["date"], m["id"]))


def pool_marks(db: DBSession, swimmer_id: int, start: date, end: date) -> list:
    rows = (
        db.query(models.SessionEntry, models.Session)
        .join(models.Session, models.SessionEntry.session_id == models.Session.id)
        .filter(models.SessionEntry.swimmer_id == swimmer_id, models.SessionEntry.attended.is_not(None),
                counts_on_register(), models.Session.status != "cancelled",
                models.Session.date >= start, models.Session.date <= end)
        .order_by(models.Session.date, models.Session.start_time, models.Session.id).all()
    )
    ranges = availability_ranges(db, [swimmer_id], start, end) if rows else {}
    out = []
    for entry, session in rows:
        slot = session.pool_slot
        time = session.start_time or (slot.time if slot else "") or ""
        out.append({
            "date": session.date.isoformat(), "part": part_of(time), "start": time or None,
            "title": session.title or session.squad or None,
            "attended": bool(entry.attended),
            "excused": not entry.attended and is_excused(ranges, swimmer_id, session.date),
        })
    return out


def build(db: DBSession, swimmer_id: int, *, land: Optional[list] = None, today: Optional[date] = None,
          date_from: Optional[date] = None, date_to: Optional[date] = None, own_plans: Optional[dict] = None) -> dict:
    """`land` is a list of {date, part, kind, minutes} (dates as dates), or None when there is none the viewer may see."""
    today = today or date.today()
    first, last, season = season_range(db, today)
    start, end = date_from or first, date_to or last
    if end < start:
        start, end = end, start
    land_marks = None
    if land is not None:
        land_marks = [{"date": i["date"].isoformat(), "part": land_part(i.get("part")), "kind": i.get("kind"),
                       "minutes": i.get("minutes")}
                      for i in sorted(land, key=lambda i: i["date"]) if start <= i["date"] <= end]
    return {
        "from": start.isoformat(), "to": end.isoformat(), "today": today.isoformat(), "season": season,
        "pool": pool_marks(db, swimmer_id, start, min(end, today)),
        "land": land_marks,
        "meets": meets_for(db, swimmer_id, start, end, own_plans),
    }
