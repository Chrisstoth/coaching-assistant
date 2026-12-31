"""The weekly timetable, from the club hub.

When this app is linked to a club hub, leadership keeps the timetable there (the Timetable builder): each slot's
day, times, name, venue, pool length, lanes and squads. The slots for this coach's squads come in here as pool
slots, paired with the slot already here for the same squad on the same day at (about) the same time, so the
sessions, registers and plans tied to it stay tied. A slot has one name everywhere: the hub's.

Changes to a date come in too: a slot cancelled in the hub is a cancelled session here, with the hub's note.

On its own, this app keeps its own timetable exactly as before. Linked, a squad the hub has slots for is changed
in the hub; starting blocks and alternating ends, which the hub doesn't hold, are still set here. Squads the hub has
no slots for (the coach's private swimmers, say) keep their own slots here. Unlinked, the hub's slots stay here as
the coach's own.

Read when it matters: as the timetable or a week is opened (at most every couple of minutes) and in the daily backstop.
"""

from __future__ import annotations

import re
import threading
import time
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import club_hub

FRESH_SECONDS = 120
NEAR_MINUTES = 60                 # a slot here this close to the hub's, same squad and day, is the same slot
HUB_FIELDS = ("day_of_week", "time", "end_time", "label", "squad", "course", "lanes", "pool_config", "venue")
CANCELLED_PREFIX = "Club hub: "
_last: dict = {"clock": None, "error": None}
_reading = threading.Lock()


def squad_key(name) -> str:
    key = re.sub(r"[^a-z0-9]", "", str(name or "").lower())
    return "pathway" if key == "juniorpathway" else key


def covers(slot_squad, squad) -> bool:
    """A slot for "Bronze" covers Bronze 1 and Bronze 2; every other squad must match exactly (the hub's rule)."""
    wanted, mine = squad_key(slot_squad), squad_key(squad)
    return bool(wanted) and (mine == wanted or (mine.startswith(wanted) and mine[len(wanted):].isdigit()))


def _minutes(value) -> Optional[int]:
    m = re.match(r"^(\d{1,2}):(\d{2})", str(value or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def mine(hub: dict, squads: set[str]) -> list[str]:
    """Which of this coach's squads the hub's slot is for."""
    return sorted({squad for squad in squads for tag in hub.get("squads") or [] if covers(tag, squad)})


def wanted(hub: dict, squads: set[str]) -> Optional[dict]:
    """The slot as this app keeps it, or None when it isn't for any of this coach's squads."""
    mine_ = mine(hub, squads)
    if not mine_:
        return None
    venue = hub.get("venue") or ""
    lower = venue.lower()
    return {
        "day_of_week": int(hub["day"]),
        "time": hub.get("start"),
        "end_time": hub.get("end") or None,
        "label": hub.get("label") or None,
        "squad": mine_[0] if len(mine_) == 1 else None,          # a slot for several of the coach's squads: every squad
        "course": {"LC": "LCM", "SC": "SCM"}.get(hub.get("course") or ""),
        "lanes": hub.get("lanes"),
        "pool_config": "deep_end" if "deep" in lower else "shallow_end" if "shallow" in lower else "full_pool",
        "venue": venue or None,
    }


def _same_slot(slot: models.PoolSlot, want: dict) -> bool:
    if slot.day_of_week != want["day_of_week"]:
        return False
    if (slot.squad or None) != want["squad"] and not (slot.squad and want["squad"] and covers(want["squad"], slot.squad)):
        return False
    a, b = _minutes(slot.time), _minutes(want["time"])
    return a is not None and b is not None and abs(a - b) <= NEAR_MINUTES


def bring_in(db: DBSession, data: dict, today: Optional[date] = None) -> dict:
    today = today or date.today()
    squads = club_hub.coach_squads(db)
    paired = {s.hub_slot_id: s for s in db.query(models.PoolSlot).filter(models.PoolSlot.hub_slot_id.isnot(None)).all()}
    unpaired = db.query(models.PoolSlot).filter(models.PoolSlot.hub_slot_id.is_(None), models.PoolSlot.active.is_(True)).all()
    added = updated = retired = 0
    kept: dict[str, models.PoolSlot] = {}
    covered: set[str] = set()               # the coach's squads the hub's timetable has slots for
    for hub in data.get("slots") or []:
        hub_id = str(hub.get("id") or "")
        if not hub_id or hub.get("day") is None or not hub.get("start"):
            continue
        want = wanted(hub, squads)
        if not want:
            continue
        covered |= {squad_key(squad) for squad in mine(hub, squads)}
        slot = paired.pop(hub_id, None)
        if not slot:
            near = sorted((s for s in unpaired if _same_slot(s, want)),
                          key=lambda s: abs((_minutes(s.time) or 0) - (_minutes(want["time"]) or 0)))
            slot = near[0] if near else None
            if slot:
                unpaired.remove(slot)
            else:
                slot = models.PoolSlot(active=True, has_blocks=False, alternate_ends=False)
                db.add(slot)
                added += 1
            slot.hub_slot_id = hub_id
        changed = not slot.active
        slot.active = True
        for field, value in want.items():
            if getattr(slot, field) != value:
                setattr(slot, field, value)
                changed = True
        if changed and slot.id:
            updated += 1
        kept[hub_id] = slot
    for slot in list(paired.values()) + [s for s in unpaired if s.squad and squad_key(s.squad) in covered]:
        # gone from the hub's timetable, or one of the coach's own that the hub's timetable now replaces
        if slot.active:
            slot.active = False
            retired += 1
    db.flush()
    cancelled = _date_changes(db, data.get("changes") or [], kept)
    db.commit()
    return {"added": added, "updated": updated, "retired": retired, "cancelled": cancelled}


def _date_changes(db: DBSession, changes: list[dict], slots: dict[str, models.PoolSlot]) -> int:
    """A date cancelled in the hub is a cancelled session here; a cancellation the hub takes back is undone."""
    from backend.services.cycle_codes import link_session
    count = 0
    for change in changes:
        slot = slots.get(str(change.get("slot") or ""))
        try:
            on = date.fromisoformat(str(change.get("date")))
        except ValueError:
            continue
        if not slot:
            continue
        session = db.query(models.Session).filter(models.Session.pool_slot_id == slot.id, models.Session.date == on).first()
        if change.get("cancelled"):
            reason = CANCELLED_PREFIX + (change.get("note") or "cancelled")
            if session and session.status == "cancelled":
                if (session.cancel_reason or "").startswith(CANCELLED_PREFIX) and session.cancel_reason != reason:
                    session.cancel_reason = reason
                continue
            if not session:
                session = models.Session(date=on, start_time=slot.time, end_time=slot.end_time, squad=slot.squad,
                                         title=slot.label, pool_slot_id=slot.id, source="club_hub")
                db.add(session)
                db.flush()
                link_session(session, db)
            session.status = "cancelled"
            session.cancel_reason = reason
            count += 1
        elif session and session.status == "cancelled" and (session.cancel_reason or "").startswith(CANCELLED_PREFIX):
            session.status = "active"            # the hub took the cancellation back
            session.cancel_reason = None
    return count


def refresh(db: DBSession) -> dict:
    """Read the hub's timetable now. Raises club_hub.HubError if the hub can't be read."""
    result = bring_in(db, club_hub._request("GET", "/api/app/timetable"))
    _last.update(clock=time.monotonic(), error=None)
    return result


def check(db: DBSession) -> dict:
    """Read the hub's timetable if it matters: linked, and not read in the last couple of minutes. Never raises."""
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


def owned_by_hub(slot: models.PoolSlot) -> bool:
    return bool(slot.hub_slot_id)
