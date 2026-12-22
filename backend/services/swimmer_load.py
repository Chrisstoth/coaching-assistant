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
from backend.services import session_notation as N
from backend.services.training_load import _group_volume, _monday

# The zones a session is counted in, gathered into what a coach asks about.
BUCKETS = {
    "recovery": ("recovery",),
    "aerobic": ("aerobic",),                 # steady aerobic
    "aerobic_build": ("aerobic_build",),
    "aerobic_fe": ("aerobic_fe",),
    "aerobic_pace": ("aerobic_pace",),
    "aerobic_drill": ("aerobic_drill",),
    "threshold": ("threshold",),
    "vo2": ("vo2",),
    "anaerobic": ("lact_tol", "race_pace", "short_race_pace", "sprint"),
    "hvo": ("hvo",),
    "underwater": ("underwater",),
    "drill_prop": ("drill_prop",),
    "drill_tech": ("drill_tech",),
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


def _uw_focus(session: models.Session, group_number: Optional[int], cache: dict) -> int:
    """Metres of the swimmer's group's swims with underwater work in them (Session Builder only)."""
    if not session.builder:
        return 0
    if session.id not in cache:
        try:
            cache[session.id] = [round(z.get("uw_focus") or 0) for z in N.session_zones(session.builder)]
        except Exception:  # noqa: BLE001 - an odd old session just has no figure
            cache[session.id] = []
    per_group = cache[session.id]
    if not per_group:
        return 0
    i = (group_number or 1) - 1
    return per_group[i] if 0 <= i < len(per_group) else per_group[0]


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
        # Carried so several weeks can be added up and still give a true rate.
        "timed_metres": sum(r["metres"] for r in timed),
        "timed_minutes": sum(r["minutes"] for r in timed),
        "zones": {name: sum(r["zones"][name] for r in rows) for name in BUCKETS},
        # swims with underwater work in them, on top of the zones (their metres are in those)
        "uw_focus": sum(r.get("uw_focus") or 0 for r in rows),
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
    uw_cache = {}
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
            "uw_focus": _uw_focus(session, entry.group_done or entry.group_planned or usual, uw_cache),
            "estimated": estimated and bool(metres),
        })

    out = []
    for i in range(weeks):
        start = _monday(today) - timedelta(weeks=i)
        sessions = by_week.get(start, [])
        out.append({"week": str(start), **_totals(sessions), "session_list": sessions})
    return {"swimmer_id": swimmer_id, "weeks": out}


def _takes_in(session: models.Session, group_id: Optional[int], members: set, slots: set) -> bool:
    """Whether this session was one of the group's. No group means the squad as a whole."""
    audience = session.audience or {}
    if (audience.get("kind") or "squad") != "squad":
        named = set(audience.get("training_group_ids") or [])
        if group_id not in named and not members & set(audience.get("swimmer_ids") or []):
            return False
    # A timetable slot none of the group swims is somebody else's session.
    return not (session.pool_slot_id and slots and session.pool_slot_id not in slots)


def _group_metres(session: models.Session, members: set, entries: dict) -> int:
    """The session as the group swam it: the set most of them did."""
    rows = [e for e in entries.get(session.id, []) if e.swimmer_id in members]
    sets = Counter(e.group_done or e.group_planned for e in rows if e.group_done or e.group_planned)
    number = sets.most_common(1)[0][0] if sets else None
    return sum(_buckets(_group_volume(session, 0, number) or {}).values())


def squad_load(db: DBSession, weeks: int = 8, today: Optional[date] = None) -> dict:
    """Weekly totals for every active swimmer, each against what their group's sessions came to.

    A group's distance for a week is every session it had, so a swimmer at all of
    them in the group's usual set comes to 100%. Sessions for picked swimmers, and
    ones with no register marks, are not part of it.
    """
    today = today or date.today()
    weeks = max(1, min(int(weeks), 52))
    swimmers = db.query(models.Swimmer).filter(models.Swimmer.active.is_(True)).order_by(models.Swimmer.name).all()
    groups = db.query(models.TrainingGroup).order_by(models.TrainingGroup.sort_order, models.TrainingGroup.id).all()
    memberships = db.query(models.GroupMembership).all()
    slots = {}
    for link in db.query(models.SwimmerSlot):
        slots.setdefault(link.swimmer_id, set()).add(link.pool_slot_id)

    first = _monday(today) - timedelta(weeks=weeks - 1)
    sessions = db.query(models.Session).filter(
        models.Session.date >= first, models.Session.date <= today,
        models.Session.status != "cancelled", models.Session.extra_session.isnot(True),
    ).all()
    entries = {}
    for entry in db.query(models.SessionEntry).filter(
            models.SessionEntry.session_id.in_([s.id for s in sessions])):
        entries.setdefault(entry.session_id, []).append(entry)
    held = [s for s in sessions if any(e.attended for e in entries.get(s.id, []))]

    def group_on(swimmer_id: int, day: date) -> Optional[int]:
        current = [m for m in memberships
                   if m.swimmer_id == swimmer_id and m.date_from <= day and (not m.date_to or m.date_to >= day)]
        return max(current, key=lambda m: m.date_from).group_id if current else None

    cache = {}

    def goal(squad: Optional[str], group_id: Optional[int], start: date) -> dict:
        key = (squad, group_id, start)
        if key not in cache:
            day = min(start + timedelta(days=6), today)
            members = {w.id for w in swimmers if w.squad == squad
                       and (group_id is None or group_on(w.id, day) == group_id)}
            theirs = set().union(*[slots.get(i, set()) for i in members]) if members else set()
            own = [s for s in held if start <= s.date <= start + timedelta(days=6)
                   and s.squad in (None, squad) and _takes_in(s, group_id, members, theirs)]
            sizes = [_group_metres(s, members, entries) for s in own]
            cache[key] = {"metres": sum(sizes), "sessions": sum(1 for m in sizes if m)}
        return cache[key]

    out = []
    for swimmer in swimmers:
        rows = weekly_load(db, swimmer.id, weeks, today)["weeks"]
        for row in rows:
            row.pop("session_list")
            start = date.fromisoformat(row["week"])
            group_id = group_on(swimmer.id, min(start + timedelta(days=6), today))
            whole = goal(swimmer.squad, group_id, start)
            row.update(group_id=group_id, target=whole["metres"], target_sessions=whole["sessions"])
        out.append({"id": swimmer.id, "name": swimmer.name, "squad": swimmer.squad,
                    "status": swimmer.status, "weeks": rows})
    return {"swimmers": out, "groups": [{"id": g.id, "name": g.name} for g in groups]}
