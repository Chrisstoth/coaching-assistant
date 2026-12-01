"""Written sessions, and moving a plan to another session (see backend/services/session_moves.py)."""
import datetime as dt
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from backend.database import get_db
from backend.services import session_moves as M

router = APIRouter()


class Move(BaseModel):
    session_id: int
    # Where the table said it was, so a plan moved meanwhile isn't moved again.
    from_date: dt.date
    from_slot_id: Optional[int] = None
    date: dt.date
    pool_slot_id: int
    with_register: Optional[bool] = None    # left out: it goes with the plan when it can


class Moves(BaseModel):
    moves: list[Move]
    # What the coach was shown. If it would now do something else, they look again first.
    reviewed: Optional[list[dict]] = None


@router.get("")
def written_sessions(date_from: Optional[dt.date] = None, date_to: Optional[dt.date] = None, db: DBSession = Depends(get_db)):
    return M.table(db, date_from, date_to)


@router.get("/day")
def day(on: dt.date, db: DBSession = Depends(get_db)):
    return M.day(db, on)


def _resolve(db: DBSession, body: Moves) -> list:
    try:
        return M.resolve(db, [m.model_dump() for m in body.moves])
    except M.MoveError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.post("/review")
def review(body: Moves, db: DBSession = Depends(get_db)):
    """What these moves would do, without doing it."""
    return {"steps": M.describe(_resolve(db, body))}


@router.post("")
def apply(body: Moves, db: DBSession = Depends(get_db)):
    steps = _resolve(db, body)
    out = M.describe(steps)
    if body.reviewed is not None and body.reviewed != out:
        raise HTTPException(status_code=409, detail="Something changed since you reviewed this. Review it again.")
    M.apply(db, steps)
    return {"steps": out}
