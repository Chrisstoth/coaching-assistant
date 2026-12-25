"""The swimmer side's land training log. Mounted under /me, behind the same sign-in
and rules page as the rest (routers/me.py).

The coach's preview is sent none of it: what was shared with them is on their own
page for the swimmer (routers/swimmer_access.py)."""
from datetime import date
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.database import get_db
from backend.routers.me import Me, ready, writer
from backend.services import land_coaches as LC
from backend.services import swimmer_land as L
from backend.services import swimmer_notes as N
from backend.services import swimmer_side as side

router = APIRouter()

HIDDEN = {"hidden": True}


class LandSession(BaseModel):
    date: date
    kind: str
    part: Optional[str] = None
    title: Optional[str] = None
    minutes: Any = None
    set_by: Optional[str] = None
    exercises: List[Any] = []
    ratings: Optional[dict] = None
    soreness: List[Any] = []
    notes: Optional[str] = None
    private: Optional[bool] = None    # "just for me"
    set_id: Optional[int] = None      # the land coach's session this was


class Routine(BaseModel):
    name: str
    session_id: int


def _own(db: DBSession, me: Me, model, row_id: int):
    row = db.get(model, row_id)
    if not row or row.swimmer_id != me.swimmer.id or getattr(row, "deleted_at", None):
        raise HTTPException(404, "Not found")
    return row


@router.get("/land")
def land(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    if me.preview:
        return HIDDEN
    today = date.today()
    rows = L.rows_for(db, me.swimmer.id)
    shown = rows[:L.LISTED]
    swims = L.next_swims(db, me.swimmer, shown)
    seeing = LC.active_for(db, me.swimmer)
    routines = db.query(models.SwimmerLandRoutine).filter(
        models.SwimmerLandRoutine.swimmer_id == me.swimmer.id).order_by(models.SwimmerLandRoutine.name).all()
    return {
        "hidden": False,
        "sessions": [{**L.own_out(r), "next_swim": swims.get(r.id),
                      "seen_by": [c.name for link, c in seeing if LC.can_see(link, r)]} for r in shown],
        "total": len(rows),
        "weeks": L.weeks(rows, today),
        "overview": L.own_overview(db, me.swimmer.id, today),
        "next_gala": L.next_gala(db, me.swimmer.id, today),
        "last_sets": L.last_sets(rows),
        "routines": [L.routine_out(r) for r in routines],
        "options": L.options(),
        "sharing": {k: s["active"] for k, s in N.sharing_state(db, me.swimmer).items() if k in ("land", "land_ai")},
        "land_coaches": [c.name for _, c in seeing],
        "sets": [LC.set_out(s, c) for s, c in LC.open_for_swimmer(db, me.swimmer)],
    }


@router.get("/land/overview")
def land_overview(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    if me.preview:
        return HIDDEN
    return {"hidden": False, "overview": L.own_overview(db, me.swimmer.id, date.today())}


@router.get("/land/progress")
def land_progress(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    if me.preview:
        return HIDDEN
    return {"hidden": False, "exercises": L.progress(L.rows_for(db, me.swimmer.id))}


@router.post("/land", status_code=201)
def add_land(body: LandSession, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    row = models.SwimmerLandSession(swimmer_id=me.swimmer.id, access_id=me.access.id)
    L.fill(row, body.model_dump())
    db.add(row)
    reasons = L.share(db, me.swimmer, row, bool(body.private))
    if body.set_id:
        LC.finish(db, me.swimmer, body.set_id, row)
        L.sync_plan(db, me.swimmer)
    db.commit()
    return {"session": L.own_out(row), "held_because": reasons}


@router.put("/land/{session_id}")
def change_land(session_id: int, body: LandSession, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    row = _own(db, me, models.SwimmerLandSession, session_id)
    L.fill(row, body.model_dump())
    # One that was never shared stays that way unless they say otherwise
    private = body.private if body.private is not None else not row.shared_at
    reasons = L.share(db, me.swimmer, row, private)
    db.commit()
    return {"session": L.own_out(row), "held_because": reasons}


@router.delete("/land/{session_id}")
def delete_land(session_id: int, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    row = _own(db, me, models.SwimmerLandSession, session_id)
    was_shared = bool(row.shared_at)
    LC.undo_for(db, row.id)
    L.remove(db, row)
    L.sync_plan(db, me.swimmer)
    db.commit()
    return {"ok": True, "was_shared": was_shared}


@router.post("/land/sets/{set_id}/skip")
def skip_set(set_id: int, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    LC.finish(db, me.swimmer, set_id, None)
    L.sync_plan(db, me.swimmer)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- their land coaches

class AskFor(BaseModel):
    land_coach_id: Optional[int] = None    # the club's
    name: Optional[str] = None             # or one of their own


def _land_coaches(db: DBSession, me: Me) -> dict:
    links = LC.links_for(db, me.swimmer.id)
    have = {c.id for _, c in links}
    club = db.query(models.LandCoach).filter(models.LandCoach.kind == "club", models.LandCoach.status == "active").order_by(
        models.LandCoach.name).all()
    return {"links": [LC.link_out(link, c, me.swimmer) for link, c in links],
            "club": [{"id": c.id, "name": c.name} for c in club if c.id not in have],
            "needs_parent": N.needs_parent(me.swimmer)}


@router.get("/land-coaches")
def my_land_coaches(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    return _land_coaches(db, me)


@router.post("/land-coaches", status_code=201)
def ask_for_land_coach(body: AskFor, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    """The club's land coach, or their own with a link to give them. Either waits for the coach."""
    invite = None
    if body.land_coach_id:
        coach = db.get(models.LandCoach, body.land_coach_id)
        if not coach or coach.kind != "club" or coach.status != "active":
            raise HTTPException(404, "That land coach isn't on the list any more.")
    else:
        coach, invite = LC.new_coach(db, body.name, "personal")
    LC.ask_for(db, me.swimmer, coach)
    db.commit()
    return {**_land_coaches(db, me), "invite": invite}


def _own_link(db: DBSession, me: Me, link_id: int) -> models.LandCoachLink:
    link = db.get(models.LandCoachLink, link_id)
    if not link or link.swimmer_id != me.swimmer.id or not link.swimmer_at:
        raise HTTPException(404, "Not found")
    return link


@router.post("/land-coaches/{link_id}/stop")
def stop_land_coach(link_id: int, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    LC.stop(db, _own_link(db, me, link_id), "swimmer")
    db.commit()
    return _land_coaches(db, me)


@router.post("/land-coaches/{link_id}/new-link")
def new_link_for_land_coach(link_id: int, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    """Only for a link nobody has opened yet. Once it's someone's sign-in it may show them
    other swimmers too, so only the coach can replace it."""
    coach = db.get(models.LandCoach, _own_link(db, me, link_id).land_coach_id)
    if coach.kind != "personal" or coach.pin_hash or coach.status != "active":
        raise HTTPException(409, "They've already signed in with their link. Ask your coach if they need a new one.")
    raw, coach.invite_hash = side.new_invite()
    db.commit()
    return {**_land_coaches(db, me), "invite": raw}


@router.post("/land/routines", status_code=201)
def save_routine(body: Routine, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    """Saves one of their sessions as a routine. The same name again replaces it."""
    name = N.tidy(body.name, 60, "the name")
    if not name:
        raise HTTPException(422, "Give the routine a name.")
    source = _own(db, me, models.SwimmerLandSession, body.session_id)
    if not source.exercises:
        raise HTTPException(422, "A routine needs at least one exercise.")
    mine = db.query(models.SwimmerLandRoutine).filter(models.SwimmerLandRoutine.swimmer_id == me.swimmer.id).all()
    row = next((r for r in mine if N.norm(r.name) == N.norm(name)), None)
    if row is None:
        if len(mine) >= L.MAX_ROUTINES:
            raise HTTPException(422, f"That's {L.MAX_ROUTINES} routines: delete one first.")
        row = models.SwimmerLandRoutine(swimmer_id=me.swimmer.id)
        db.add(row)
    row.name, row.kind, row.minutes, row.set_by = name, source.kind, source.minutes, source.set_by
    row.exercises = list(source.exercises)
    db.commit()
    return {"routine": L.routine_out(row)}


@router.delete("/land/routines/{routine_id}")
def delete_routine(routine_id: int, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    db.delete(_own(db, me, models.SwimmerLandRoutine, routine_id))
    db.commit()
    return {"ok": True}
