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
from backend.services import swimmer_land as L
from backend.services import swimmer_notes as N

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
    routines = db.query(models.SwimmerLandRoutine).filter(
        models.SwimmerLandRoutine.swimmer_id == me.swimmer.id).order_by(models.SwimmerLandRoutine.name).all()
    return {
        "hidden": False,
        "sessions": [{**L.own_out(r), "next_swim": swims.get(r.id)} for r in shown],
        "total": len(rows),
        "weeks": L.weeks(rows, today),
        "next_gala": L.next_gala(db, me.swimmer.id, today),
        "last_sets": L.last_sets(rows),
        "routines": [L.routine_out(r) for r in routines],
        "options": L.options(),
        "sharing": {k: s["active"] for k, s in N.sharing_state(db, me.swimmer).items() if k in ("land", "land_ai")},
    }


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
    L.remove(db, row)
    db.commit()
    return {"ok": True, "was_shared": was_shared}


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
