"""Find sessions by what they are: written or not, which day and time, which group or swimmer, and tags.

One filter, used by the Sessions page and by the staff (``find_sessions`` in staff_tools.py), so they
always agree on what "all the Monday PM sessions" or "sessions for the Girls group" means.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session as DBSession, joinedload, selectinload

from backend import models
from backend.services.session_moves import is_written

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
LIMIT = 300


def _norm(tag: str) -> str:
    return " ".join(str(tag or "").strip().split())[:30]


def clean_tags(tags) -> list[str]:
    seen, out = set(), []
    for t in tags or []:
        t = _norm(t)
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:12]


def derived_tags(s: models.Session) -> list[str]:
    """Tags every session has without being told: what it works on, who it is for, where it is swum."""
    out = []
    if s.energy_system_focus:
        out.append(str(s.energy_system_focus).strip().capitalize())
    kind = (s.audience or {}).get("kind")
    if kind in ("group", "swimmer", "camp"):
        out.append({"group": "Group session", "swimmer": "Individual", "camp": "Camp"}[kind])
    if s.extra_session:
        out.append("Extra")
    if s.taken_by_other:
        out.append("Covered")
    if s.course:
        out.append(s.course)
    return out


def all_tags(s: models.Session) -> list[str]:
    stored = clean_tags(s.tags)
    seen = {t.lower() for t in stored}
    return stored + [t for t in derived_tags(s) if t.lower() not in seen]


def _clock(value) -> str:
    return str(value or "")[:5]


def _group_match(s: models.Session, group: models.TrainingGroup, member_ids: set) -> bool:
    aud = s.audience or {}
    if group.id in [int(i) for i in (aud.get("training_group_ids") or []) if str(i).isdigit()]:
        return True
    name = (group.name or "").strip().lower()
    if name and name in (aud.get("label") or "").lower():
        return True
    if name and any(name in (g.description or "").lower() for g in s.groups):
        return True
    builder_groups = (s.builder or {}).get("groups") or []
    if name and any(name in str((g or {}).get("name") or (g or {}).get("label") or "").lower() for g in builder_groups if isinstance(g, dict)):
        return True
    picked = {int(i) for i in (aud.get("swimmer_ids") or []) if str(i).isdigit()}
    return bool(member_ids and picked and picked <= member_ids)


def _swimmer_why(s: models.Session, swimmer: models.Swimmer) -> Optional[str]:
    aud = s.audience or {}
    if swimmer.id in {int(i) for i in (aud.get("swimmer_ids") or []) if str(i).isdigit()}:
        return "meant for them"
    for g in s.groups:
        if swimmer.id in {int(i) for i in (g.target_swimmer_ids or []) if str(i).isdigit()}:
            return "in a group set for them"
        for sg in g.sub_groups:
            if swimmer.id in {int(i) for i in (sg.swimmer_ids or []) if str(i).isdigit()}:
                return "in one of its groups"
    first = (swimmer.name or "").split(" ")[0].lower()
    if first and any(first in str(k).lower() for k in (s.individual_mods or {})):
        return "has a note on it"
    if any(e.swimmer_id == swimmer.id and e.attended for e in s.entries):
        return "was there"
    return None


def find(db: DBSession, *, text: str = "", date_from: Optional[date] = None, date_to: Optional[date] = None,
         squad: str = "", written: Optional[bool] = None, ready: Optional[bool] = None,
         weekday: Optional[int] = None, time: str = "", group_id: Optional[int] = None, swimmer_id: Optional[int] = None,
         tag: str = "", status: str = "", registered: Optional[bool] = None, limit: int = 100) -> dict:
    q = db.query(models.Session).options(
        selectinload(models.Session.groups).selectinload(models.SessionGroup.sub_groups),
        selectinload(models.Session.entries), joinedload(models.Session.pool_slot))
    if date_from:
        q = q.filter(models.Session.date >= date_from)
    if date_to:
        q = q.filter(models.Session.date <= date_to)
    if squad:
        q = q.filter(models.Session.squad == squad)
    if status:
        q = q.filter(models.Session.status == status)
    group = db.get(models.TrainingGroup, group_id) if group_id else None
    member_ids: set = set()
    if group:
        member_ids = {m.swimmer_id for m in group.memberships if getattr(m, "date_to", None) is None}
    swimmer = db.get(models.Swimmer, swimmer_id) if swimmer_id else None
    needle = (text or "").strip().lower()
    want_tag = _norm(tag).lower()

    rows, total = [], 0
    for s in q.order_by(models.Session.date.desc(), models.Session.start_time.desc(), models.Session.id.desc()).all():
        wr = is_written(s)
        if written is not None and wr != written:
            continue
        if ready is not None and bool(s.plan_ready_at) != ready:
            continue
        if weekday is not None and s.date.weekday() != weekday:
            continue
        if time and _clock(s.start_time) != _clock(time):
            continue
        tags = all_tags(s)
        if want_tag and want_tag not in {t.lower() for t in tags}:
            continue
        if registered is not None:
            taken = any(e.attended is not None for e in s.entries)
            if taken != registered:
                continue
        if group and not _group_match(s, group, member_ids):
            continue
        why = None
        if swimmer:
            why = _swimmer_why(s, swimmer)
            if not why:
                continue
        if needle:
            hay = " ".join(str(x or "") for x in (s.title, s.coach_intent, s.coach_notes, s.squad, " ".join(tags),
                                                   " ".join(g.description or "" for g in s.groups))).lower()
            if needle not in hay:
                continue
        total += 1
        if len(rows) >= min(max(limit, 1), LIMIT):
            continue
        slot = s.pool_slot
        rows.append({
            "id": s.id, "date": s.date.isoformat(), "weekday": DAYS[s.date.weekday()],
            "start_time": s.start_time, "end_time": s.end_time, "squad": s.squad,
            "title": s.title or (slot.label if slot else None), "slot": (slot.label or slot.time) if slot else None,
            "status": s.status or "completed", "written": wr, "ready": bool(s.plan_ready_at),
            "registered": any(e.attended is not None for e in s.entries),
            "focus": s.energy_system_focus, "cycle_code": s.cycle_code, "intent": (s.coach_intent or "")[:200] or None,
            "audience": (s.audience or {}).get("label"),
            "groups": [g.description for g in sorted(s.groups, key=lambda g: g.group_number) if g.description],
            "tags": all_tags(s), "own_tags": clean_tags(s.tags), "why": why,
        })
    return {"sessions": rows, "total": total, "shown": len(rows)}


def facets(db: DBSession) -> dict:
    """What can be picked in the filters: the timetable's day-and-time slots, the groups, every tag in use."""
    slots, seen = [], set()
    for sl in db.query(models.PoolSlot).filter(models.PoolSlot.active.is_(True)).order_by(models.PoolSlot.day_of_week, models.PoolSlot.time).all():
        key = (sl.day_of_week, sl.time)
        if key in seen:
            continue
        seen.add(key)
        slots.append({"weekday": sl.day_of_week, "time": sl.time, "label": f"{DAYS[sl.day_of_week][:3]} {sl.time}" + (f" · {sl.label}" if sl.label else "")})
    groups = [{"id": g.id, "name": g.name, "squad": g.squad}
              for g in db.query(models.TrainingGroup).filter(models.TrainingGroup.active.is_(True)).order_by(models.TrainingGroup.sort_order, models.TrainingGroup.name).all()]
    tags: dict[str, int] = {}
    for s in db.query(models.Session).options(joinedload(models.Session.pool_slot)).all():
        for t in all_tags(s):
            tags[t] = tags.get(t, 0) + 1
    return {"slots": slots, "groups": groups, "tags": [{"tag": t, "count": n} for t, n in sorted(tags.items(), key=lambda x: (-x[1], x[0]))]}
