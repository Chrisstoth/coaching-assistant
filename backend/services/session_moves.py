"""Moving a written plan to the timetable session it was meant for.

A plan is easily written on the wrong session. Changing the date or time in the
Session Builder only changes the plan: it stays attached to the session it was
opened from. Here the coach sends plans to other sessions, several at once.

``resolve`` works out everything a set of moves would do, without doing it, so
the coach reviews exactly what ``apply`` then does (all of it, or none of it):

- A plan already on the session it's sent to swaps places, unless it is being
  moved somewhere itself.
- What happened (register, notes, debrief) goes with the plan unless the coach
  says otherwise, or the other session has its own. It then stays, and the loads
  of those who came are worked out again from the plan now on that session.
"""
from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session as DBSession, joinedload, selectinload

from backend import models
from backend.services import session_builder as B
from backend.services import session_notation as N
from backend.services.cycle_codes import link_session

# What belongs to the plan, and what belongs to the session as it happened.
PLAN_FIELDS = ("title", "coach_intent", "coach_notes", "energy_analysis", "individual_mods", "builder", "audience",
               "extra_session", "targets", "plan_ready_at", "planned_content", "register_group_count", "source")
RECORD_FIELDS = ("as_swum", "register_revision", "register_client_saved_at", "register_saved_at",
                 "taken_by_other", "taken_by", "debrief_skipped_at")
# Table, and its own copy of the session's date (kept in step when it moves).
RECORD_TABLES = (
    (models.SessionEntry, None), (models.SwimmerSessionLoad, "session_date"), (models.SwimmerObservation, "date"),
    (models.SessionNote, None), (models.SessionDebrief, "date"), (models.BenchmarkLog, "date"),
    (models.AIAnalysis, None), (models.SwimmerCurrentNote, None),
)


class MoveError(ValueError):
    """The moves can't be made as asked; the message is for the coach."""


# ---------------------------------------------------------------- reading a session

def is_written(s: models.Session) -> bool:
    """There is a plan here, not only an opened (or timetabled) session."""
    if s.builder:
        b = s.builder
        return bool((b.get("title") or "").strip() or any((a or "").strip() for a in b.get("aims") or [])
                    or any(x.get("items") or str(x.get("text") or "").strip() for x in b.get("blocks") or []))
    for g in s.groups or []:
        sets = g.sets
        if isinstance(sets, dict):
            sets = sets.get("raw") or sets.get("text")
        if any(str(x or "").strip() for x in (sets if isinstance(sets, list) else [sets])):
            return True
        if (g.description or "").strip() or any((g.volume_breakdown or {}).values()):
            return True
    return False


def on_timetable(s: models.Session) -> bool:
    return bool(s.pool_slot and s.date and s.pool_slot.day_of_week == s.date.weekday())


def _picks_only(s: models.Session) -> bool:
    """An extra session's register that only holds the swimmers picked for it, marked in by the app."""
    return bool(s.extra_session and not s.register_saved_at and all(B._untouched(e) for e in s.entries or []))


def _register_taken(s: models.Session) -> bool:
    return bool(s.register_saved_at or (any(e.attended is not None for e in s.entries or []) and not _picks_only(s)))


def what_happened(db: DBSession, s: models.Session) -> list:
    """The record kept of a session, in words: register, notes, debrief..."""
    out = ["register"] if _register_taken(s) else []
    for model, name in ((models.SessionNote, "poolside notes"), (models.SessionDebrief, "debrief"),
                        (models.SwimmerObservation, "swimmer observations"), (models.BenchmarkLog, "benchmarks")):
        if db.query(model.id).filter(model.session_id == s.id).first():
            out.append(name)
    return out


def _clock(value) -> Optional[int]:
    return N.clock_mins(value) if value else None


def _day_text(d: date) -> str:
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}"


def slot_text(d: date, slot: Optional[models.PoolSlot], start: Optional[str] = None) -> str:
    if slot and slot.day_of_week == d.weekday():
        label = (slot.label or "").strip()
        return f"{_day_text(d)}, {label + ' ' if label else ''}{slot.time}"
    return f"{_day_text(d)}{', ' + start if start else ''} (not on the timetable)"


def place(s: models.Session) -> str:
    return slot_text(s.date, s.pool_slot, s.start_time)


def plan_name(s: models.Session) -> str:
    return (s.title or "").strip() or "Untitled plan"


def suggest(s: models.Session, slots: list) -> Optional[models.PoolSlot]:
    """The timetable session a plan's own date and time say it's for, when that isn't the one it's on."""
    if not s.pool_slot_id or s.status == "cancelled":
        return None                                       # outside the timetable on purpose, or not happening
    start = _clock(s.start_time)
    squad = s.squad or (s.pool_slot.squad if s.pool_slot else None)
    day_slots = [x for x in slots if x.day_of_week == s.date.weekday() and _clock(x.time) is not None]
    day_slots = [x for x in day_slots if x.squad == squad] or day_slots
    if start is None or not day_slots:
        return None
    best = min(day_slots, key=lambda x: (abs(_clock(x.time) - start), x.id != s.pool_slot_id))
    if best.id == s.pool_slot_id:
        return None
    if on_timetable(s):
        here = _clock(s.pool_slot.time)
        if here is not None and abs(here - start) <= abs(_clock(best.time) - start):
            return None
    return best if abs(_clock(best.time) - start) <= 90 else None


def _active_slots(db: DBSession) -> list:
    return db.query(models.PoolSlot).filter(models.PoolSlot.active.is_(True)).order_by(
        models.PoolSlot.day_of_week, models.PoolSlot.time, models.PoolSlot.id).all()


def table(db: DBSession, date_from: Optional[date] = None, date_to: Optional[date] = None) -> dict:
    """Every written session, for the coach's table."""
    q = db.query(models.Session).options(selectinload(models.Session.groups), joinedload(models.Session.pool_slot),
                                         selectinload(models.Session.entries))
    if date_from:
        q = q.filter(models.Session.date >= date_from)
    if date_to:
        q = q.filter(models.Session.date <= date_to)
    slots = _active_slots(db)
    rows = []
    for s in q.order_by(models.Session.date, models.Session.start_time, models.Session.id).all():
        if not is_written(s):
            continue
        slot = s.pool_slot
        hint = suggest(s, slots)
        aims = [a for a in ((s.builder or {}).get("aims") or []) if (a or "").strip()]
        rows.append({
            "id": s.id, "date": s.date.isoformat(), "pool_slot_id": s.pool_slot_id, "place": place(s),
            "slot_label": (slot.label or slot.time) if slot else None, "slot_time": slot.time if slot else None,
            "on_timetable": on_timetable(s),
            # attached to a session that isn't on that day, so the calendar can't show it
            "lost": bool(s.pool_slot_id and not on_timetable(s)),
            "start_time": s.start_time, "end_time": s.end_time, "squad": s.squad, "title": s.title,
            "aims": "; ".join(aims) or s.coach_intent or "",
            "groups": [g.description for g in sorted(s.groups, key=lambda g: g.group_number) if g.description],
            "metres": max((sum(v or 0 for v in (g.volume_breakdown or {}).values()) for g in s.groups), default=0) or None,
            "status": s.status or "completed", "plan_ready": bool(s.plan_ready_at), "register_taken": _register_taken(s),
            "suggestion": {"date": s.date.isoformat(), "pool_slot_id": hint.id, "place": slot_text(s.date, hint)} if hint else None,
        })
    return {"sessions": rows}


def _session_at(db: DBSession, on: date, slot_id: int) -> Optional[models.Session]:
    rows = db.query(models.Session).filter(models.Session.date == on, models.Session.pool_slot_id == slot_id).all()
    # Should a session somehow be there twice: the one with the plan, then the one with the register.
    return max(rows, key=lambda s: (is_written(s), bool(s.register_saved_at), s.id)) if rows else None


def day(db: DBSession, on: date) -> list:
    """A day's timetable sessions and what is on each, to choose where a plan goes."""
    out = []
    for slot in _active_slots(db):
        if slot.day_of_week != on.weekday():
            continue
        s = _session_at(db, on, slot.id)
        out.append({
            "pool_slot_id": slot.id, "label": slot.label or slot.time, "time": slot.time, "end_time": slot.end_time,
            "squad": slot.squad, "session_id": s.id if s else None,
            "plan": plan_name(s) if s and is_written(s) else None,
            "cancelled": bool(s and s.status == "cancelled"),
        })
    return out


# ---------------------------------------------------------------- working it out

@dataclass
class Step:
    src: models.Session
    date: date
    slot: models.PoolSlot
    dst: Optional[models.Session]
    wanted: bool = True                 # what happened should go with it, if it can
    swapped: bool = False               # moved to make room, not asked for
    happened: list = field(default_factory=list)
    goes: bool = False
    can_go: bool = False
    warnings: list = field(default_factory=list)

    @property
    def key(self):
        return (self.date, self.slot.id)


def _and(words: list) -> str:
    return " and ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)


def resolve(db: DBSession, moves: list) -> list:
    """What these moves would do. Raises MoveError when they can't be made."""
    steps: list[Step] = []
    seen = set()
    for m in moves:
        s = db.query(models.Session).filter(models.Session.id == m["session_id"]).first()
        if not s or not is_written(s):
            raise MoveError("One of these plans has been moved or deleted since the table was loaded. Reload it and try again.")
        name = plan_name(s)
        if s.date != m["from_date"] or s.pool_slot_id != m.get("from_slot_id"):
            raise MoveError(f"“{name}” has moved since the table was loaded. Reload it and try again.")
        if s.id in seen:
            raise MoveError(f"“{name}” is listed twice.")
        seen.add(s.id)
        slot = db.query(models.PoolSlot).filter(models.PoolSlot.id == m["pool_slot_id"]).first()
        if not slot or not slot.active:
            raise MoveError(f"Choose a timetable session for “{name}”.")
        if slot.day_of_week != m["date"].weekday():
            raise MoveError(f"{slot.label or slot.time} isn't on a {m['date'].strftime('%A')}.")
        if (m["date"], slot.id) == (s.date, s.pool_slot_id):
            continue
        steps.append(Step(src=s, date=m["date"], slot=slot, dst=_session_at(db, m["date"], slot.id),
                          wanted=m.get("with_register") is not False))

    taken: dict = {}
    for st in steps:
        if st.key in taken:
            raise MoveError(f"“{plan_name(taken[st.key].src)}” and “{plan_name(st.src)}” are both going to "
                            f"{slot_text(st.date, st.slot)}. Choose a different session for one of them.")
        taken[st.key] = st
        if st.dst and st.dst.status == "cancelled":
            raise MoveError(f"{slot_text(st.date, st.slot)} is cancelled, so “{plan_name(st.src)}” can't go there.")

    # A plan already there takes the place this one leaves.
    moving = {st.src.id for st in steps}
    for st in list(steps):
        there = st.dst
        if not there or there.id in moving or not is_written(there):
            continue
        back = (st.src.date, st.src.pool_slot_id)
        if back in taken or not on_timetable(st.src) or not st.src.pool_slot.active or st.src.status == "cancelled":
            raise MoveError(f"“{plan_name(there)}” is already on {slot_text(st.date, st.slot)}. "
                            f"Choose where it should go as well.")
        swap = Step(src=there, date=st.src.date, slot=st.src.pool_slot, dst=st.src, wanted=False, swapped=True)
        steps.append(swap)
        taken[back] = swap
        moving.add(there.id)

    for st in steps:
        st.happened = what_happened(db, st.src)
    there_happened = {st.dst.id: what_happened(db, st.dst) for st in steps if st.dst}

    def settle(wants) -> dict:
        """Whose register goes: never onto a session that keeps its own."""
        goes = {st.src.id: bool(st.happened) and wants(st) for st in steps}
        while True:
            stuck = [st.src.id for st in steps if goes[st.src.id] and st.dst and there_happened[st.dst.id]
                     and not goes.get(st.dst.id)]
            if not stuck:
                return goes
            for i in stuck:
                goes[i] = False

    goes = settle(lambda st: st.wanted)
    for st in steps:
        st.goes = goes[st.src.id]
        st.can_go = st.goes or (not st.swapped and settle(lambda x, me=st: x.wanted or x is me)[st.src.id])
        to = slot_text(st.date, st.slot)
        if st.happened and not st.goes:
            why = "" if st.can_go or st.swapped else ", because the other session has its own"
            st.warnings.append(f"Stays on {place(st.src)}{why}: {_and(st.happened)}.")
        stays = there_happened[st.dst.id] if st.dst and not goes.get(st.dst.id) else []
        if stays:
            st.warnings.append(f"{to} keeps its own {_and(stays)}. Anyone marked in there is put in this plan's groups, "
                               f"and their metres are worked out from it.")
        if st.src.squad and st.slot.squad and st.src.squad != st.slot.squad:
            st.warnings.append(f"It was written for {st.src.squad}; that session is {st.slot.squad}.")
        if st.dst and st.dst.status == "dismissed":
            st.warnings.append(f"{to} was hidden from Home. It will show there again.")
    return steps


def describe(steps: list) -> list:
    return [{
        "session_id": st.src.id, "title": plan_name(st.src), "from": place(st.src), "to": slot_text(st.date, st.slot),
        "swapped": st.swapped, "happened": _and(st.happened), "register_goes": st.goes, "register_can_go": st.can_go,
        "warnings": list(st.warnings),
    } for st in steps]


# ---------------------------------------------------------------- doing it

def apply(db: DBSession, steps: list) -> None:
    """Make the moves, all together. Nothing is kept if any part fails."""
    try:
        _apply(db, steps)
        db.commit()
    except Exception:
        db.rollback()
        raise


def _ids(db: DBSession, model, session_id: int, *where) -> list:
    return [i for (i,) in db.query(model.id).filter(model.session_id == session_id, *where).all()]


def _point(db: DBSession, model, ids: list, values: dict) -> None:
    if ids:
        db.query(model).filter(model.id.in_(ids)).update(values, synchronize_session=False)


def _fresh(db: DBSession) -> None:
    """Rows were changed underneath the loaded objects: read them again."""
    db.flush()
    db.expire_all()


def _move_records(db: DBSession, steps: list, rows: dict) -> None:
    """Hand each register (and all that goes with it) to its new session.

    Through a stand-in session, so two that change places never meet: a swimmer
    can only be on one session's register once."""
    held = []
    for st in (x for x in steps if x.goes):
        stand_in = models.Session(date=st.date, status="dismissed", source="moving")
        db.add(stand_in)
        db.flush()
        ids = {model: _ids(db, model, st.src.id) for model, _ in RECORD_TABLES}
        ids[models.StaffNote] = _ids(db, models.StaffNote, st.src.id, or_(
            models.StaffNote.trigger.is_(None), models.StaffNote.trigger != "builder"))
        ops = [i for (i,) in db.query(models.AIOperation.id).filter(
            models.AIOperation.entity_type == "session", models.AIOperation.entity_id == st.src.id).all()]
        held.append((st, stand_in.id, st.src.date, rows[st.src.id].id, ids, ops))
    for _st, stand_in, _was, _to, ids, _ops in held:
        for model, found in ids.items():
            _point(db, model, found, {"session_id": stand_in})
    for st, stand_in, was, to, ids, ops in held:
        for model, dated in RECORD_TABLES:
            if dated and ids[model]:
                q = db.query(model).filter(model.id.in_(ids[model]))
                if model is not models.SwimmerSessionLoad:      # an observation made on another day keeps its date
                    q = q.filter(getattr(model, dated) == was)
                q.update({dated: st.date}, synchronize_session=False)
        for model, found in ids.items():
            _point(db, model, found, {"session_id": to})
        _point(db, models.AIOperation, ops, {"entity_id": to})
        db.query(models.Session).filter(models.Session.id == stand_in).delete(synchronize_session="fetch")


def _refit_register(db: DBSession, s: models.Session) -> None:
    """The plan under a register changed: put those who came in its groups, and work their metres out again."""
    groups = sorted(s.groups or [], key=lambda g: g.group_number)
    number: dict = {}
    for g in groups:
        for sid in g.target_swimmer_ids or []:
            number.setdefault(sid, g.group_number)
    known = {g.group_number for g in groups}
    only = groups[0].group_number if len(groups) == 1 else None
    loads = db.query(models.SwimmerSessionLoad).filter(models.SwimmerSessionLoad.session_id == s.id)
    counted = s.status == "completed" or loads.first() is not None
    loads.delete(synchronize_session="fetch")
    for e in s.entries or []:
        planned = number.get(e.swimmer_id) or only
        e.group_planned, e.sub_group_planned = planned, None
        if not e.attended or not groups:
            continue                              # with no plan there, what the coach marked stays as it was
        done = planned or (e.group_done if e.group_done in known else None)
        if done != e.group_done:
            e.group_done, e.sub_group_done = done, None
        volume, label = B.swum_volume(groups, e.swimmer_id, e.group_done, e.sub_group_done)
        if counted and volume:
            db.add(models.SwimmerSessionLoad(
                swimmer_id=e.swimmer_id, session_id=s.id, session_date=s.date, group_number=e.group_done,
                sub_group_label=label, volume_breakdown=volume))
    db.flush()


def _nothing_left(db: DBSession, s: models.Session) -> bool:
    """Only an empty shell remains; the timetable shows the session without it."""
    if s.status in ("cancelled", "dismissed") or s.taken_by_other or s.register_saved_at or s.debrief_skipped_at:
        return False
    for model, _ in RECORD_TABLES:
        where = [models.SessionEntry.attended.isnot(None)] if model is models.SessionEntry else []
        if db.query(model.id).filter(model.session_id == s.id, *where).first():
            return False
    return not db.query(models.StaffNote.id).filter(models.StaffNote.session_id == s.id).first()


def _apply(db: DBSession, steps: list) -> None:
    today = date.today()
    src = {st.src.id: st.src for st in steps}

    # Take everything down first, so plans changing places never overwrite each other.
    was = {}
    for i, s in src.items():
        was[i] = {
            "plan": {f: copy.deepcopy(getattr(s, f)) for f in PLAN_FIELDS},
            "record": {f: copy.deepcopy(getattr(s, f)) for f in RECORD_FIELDS},
            "focus": s.energy_system_focus, "course": s.course, "status": s.status,
            "start": s.start_time, "end": s.end_time, "picks_only": _picks_only(s),
            "groups": _ids(db, models.SessionGroup, i),
            "comments": _ids(db, models.StaffNote, i, models.StaffNote.trigger == "builder"),
            "items": _ids(db, models.ImportItem, i),
        }
    for i in src:            # marked in by the app for the plan: they're marked in where it goes
        if was[i]["picks_only"]:
            db.query(models.SessionEntry).filter(models.SessionEntry.session_id == i).delete(synchronize_session="fetch")
    _fresh(db)

    rows: dict = {}
    for st in steps:
        target = st.dst
        if target is None:
            target = models.Session(date=st.date, pool_slot_id=st.slot.id, squad=st.slot.squad, course=st.slot.course,
                                    start_time=st.slot.time, end_time=st.slot.end_time, status="active", source="builder")
            db.add(target)
            db.flush()
            link_session(target, db)
        elif target.id not in src:
            for g in list(target.groups or []):      # an unwritten session there: its empty groups make way
                db.delete(g)
        rows[st.src.id] = target
    _fresh(db)

    _move_records(db, steps, rows)
    for i, target in rows.items():
        _point(db, models.SessionGroup, was[i]["groups"], {"session_id": target.id})
        _point(db, models.StaffNote, was[i]["comments"], {"session_id": target.id})
        _point(db, models.ImportItem, was[i]["items"], {"session_id": target.id})
    _fresh(db)

    arrived = {t.id for t in rows.values()}
    left = [s for i, s in src.items() if i not in arrived]
    for st in steps:
        if st.goes:
            for f in RECORD_FIELDS:
                setattr(st.src, f, False if f == "taken_by_other" else None)
    for s in left:
        if not s.builder:
            s.energy_system_focus = None
        for f in PLAN_FIELDS:
            if f != "source":
                setattr(s, f, False if f == "extra_session" else None)
        if on_timetable(s):
            s.start_time, s.end_time = s.pool_slot.time, s.pool_slot.end_time
    db.flush()

    for st in steps:
        target, w = rows[st.src.id], was[st.src.id]
        plan = w["plan"]
        for f in PLAN_FIELDS:
            setattr(target, f, plan[f])
        if not plan["builder"]:
            target.energy_system_focus = w["focus"]
        target.squad = target.squad or st.slot.squad
        target.course = target.course or st.slot.course or w["course"]
        # The coach's own times stand if they fit the session it's going to.
        start, slot_start = _clock(w["start"]), _clock(st.slot.time)
        fits = start is not None and slot_start is not None and abs(start - slot_start) <= 30
        target.start_time, target.end_time = (w["start"], w["end"] or st.slot.end_time) if fits else (
            st.slot.time, st.slot.end_time)
        if st.goes:
            for f in RECORD_FIELDS:
                setattr(target, f, w["record"][f])
        if plan["builder"]:
            b = copy.deepcopy(plan["builder"])
            b.update(date=st.date.isoformat(), start=target.start_time or "", end=target.end_time or "",
                     slot=B.slot_of(target.start_time), planKey=uuid.uuid4().hex)
            b["weekKey"] = B.week_key(target, db) or b.get("weekKey") or ""
            B.write_builder(db, target, b)
        db.flush()
        if plan["extra_session"]:
            target.audience = None
            db.flush()
            db.refresh(target, ["groups"])
            B.set_audience(db, target, plan["audience"])
    _fresh(db)

    for st in steps:
        target, w = rows[st.src.id], was[st.src.id]
        if st.goes:
            target.status = "active" if w["status"] in ("cancelled", "dismissed") else w["status"]
        elif what_happened(db, target):             # it kept its own register, under a new plan
            if target.status == "dismissed":
                target.status = "active"
            _refit_register(db, target)
        else:
            swum = w["status"] == "completed" and not st.happened and st.date <= today
            target.status = "completed" if swum else "active"
    db.flush()
    for s in left:
        if what_happened(db, s):
            _refit_register(db, s)
            continue
        if s.status not in ("cancelled", "dismissed"):
            s.status = "active"
        db.flush()
        if _nothing_left(db, s):
            db.delete(s)
    db.flush()
