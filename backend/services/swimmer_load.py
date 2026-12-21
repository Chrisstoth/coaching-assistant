"""What a swimmer actually swam, week by week: their sessions, metres and kind of work.

Worked from the register: a session counts when the swimmer was marked in. The
metres are those of the group they were put in; where the register doesn't say
which group, the group they were planned for (or their usual one) is used and
the session is marked as estimated.
"""
from collections import Counter
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services.training_load import _group_volume, _monday

# The zones a session is counted in, gathered into what a coach asks about.
BUCKETS = {
    "aerobic": ("recovery", "aerobic"),
    "threshold": ("threshold",),
    "vo2": ("vo2",),
    "anaerobic": ("lact_tol", "race_pace", "short_race_pace", "sprint"),
    "kick": ("kicking",),
    "unmarked": ("unspecified",),
}


def _clock(text) -> Optional[int]:
    try:
        hours, minutes = str(text).split(":")[:2]
        return int(hours) * 60 + int(minutes)
    except (ValueError, TypeError):
        return None


def session_minutes(session: models.Session) -> Optional[int]:
    """Pool time, from the session's own times or else its timetable slot."""
    slot = session.pool_slot
    for start, end in ((session.start_time, session.end_time),
                       (slot.time, slot.end_time) if slot else (None, None)):
        a, b = _clock(start), _clock(end)
        if a is not None and b is not None and b > a:
            return b - a
    return None


def _buckets(volume: dict) -> dict:
    return {name: round(sum(float(volume.get(z) or 0) for z in zones)) for name, zones in BUCKETS.items()}


def _per_hour(metres: int, minutes: int) -> Optional[int]:
    return round(metres / minutes * 60) if metres and minutes else None


def _totals(rows: list) -> dict:
    """Added up over sessions. Metres an hour only uses sessions with both figures."""
    timed = [r for r in rows if r["metres"] and r["minutes"]]
    return {
        "sessions": len(rows),
        "metres": sum(r["metres"] or 0 for r in rows),
        "minutes": sum(r["minutes"] or 0 for r in rows),
        "metres_per_hour": _per_hour(sum(r["metres"] for r in timed), sum(r["minutes"] for r in timed)),
        "zones": {name: sum(r["zones"][name] for r in rows) for name in BUCKETS},
        "without_distance": sum(1 for r in rows if not r["metres"]),
    }


def weekly_load(db: DBSession, swimmer_id: int, weeks: int = 8, today: Optional[date] = None) -> dict:
    """The last ``weeks`` weeks (Monday start), newest first, with every session in each."""
    today = today or date.today()
    weeks = max(1, min(int(weeks), 52))
    first = _monday(today) - timedelta(weeks=weeks - 1)

    rows = (
        db.query(models.SessionEntry, models.Session)
        .join(models.Session, models.SessionEntry.session_id == models.Session.id)
        .filter(
            models.SessionEntry.swimmer_id == swimmer_id,
            models.SessionEntry.attended.is_(True),
            models.Session.date >= first,
            models.Session.date <= today,
            models.Session.status != "cancelled",
        )
        .order_by(models.Session.date, models.Session.start_time)
        .all()
    )
    recorded = {
        load.session_id: load.volume_breakdown
        for load in db.query(models.SwimmerSessionLoad).filter(
            models.SwimmerSessionLoad.swimmer_id == swimmer_id,
            models.SwimmerSessionLoad.session_date >= first,
        )
    }
    groups_done = Counter(e.group_done for e, _ in rows if e.group_done).most_common(1)
    usual = groups_done[0][0] if groups_done else None

    by_week = {}
    for entry, session in rows:
        volume = recorded.get(session.id)
        estimated = False
        if not volume:
            volume = _group_volume(session, swimmer_id, entry.group_done or entry.group_planned or usual)
            estimated = not entry.group_done and len(session.groups or []) > 1
        zones = _buckets(volume or {})
        metres = sum(zones.values()) or None
        minutes = session_minutes(session)
        by_week.setdefault(_monday(session.date), []).append({
            "session_id": session.id,
            "date": str(session.date),
            "start_time": session.start_time,
            "title": session.title or (session.pool_slot.label if session.pool_slot else None) or "Session",
            "metres": metres,
            "minutes": minutes,
            "metres_per_hour": _per_hour(metres, minutes),
            "zones": zones,
            "estimated": estimated and bool(metres),
        })

    out = []
    for i in range(weeks):
        start = _monday(today) - timedelta(weeks=i)
        sessions = by_week.get(start, [])
        out.append({"week": str(start), **_totals(sessions), "session_list": sessions})
    return {"swimmer_id": swimmer_id, "weeks": out}
