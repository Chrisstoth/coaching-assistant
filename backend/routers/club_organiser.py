"""The Club Organiser check, and pairing its swimmers with the squad here
(Settings > Club Organiser check).

The check is read-only. The username and password arrive for one request, are
used to sign in, and are dropped: they are not saved, logged, or sent back.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.services import club_organiser, club_organiser_links
from backend.services.club_organiser_links import LinkError

router = APIRouter()


class CheckIn(BaseModel):
    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=200, repr=False)
    club_no: str = Field(default=club_organiser.DEFAULT_CLUB_NO, max_length=12, pattern=r"^\d+$")
    section_no: str = Field(default=club_organiser.DEFAULT_SECTION_NO, max_length=12, pattern=r"^\d+$")
    session_no: Optional[str] = Field(default=None, max_length=40, pattern=r"^\d+,\d{4}-\d{2}-\d{2}$")


class PairIn(BaseModel):
    swimmer_id: int
    co_user_id: str = Field(..., min_length=1, max_length=12, pattern=r"^\d+$")
    co_name: Optional[str] = Field(default=None, max_length=120)


class PairsIn(BaseModel):
    links: list[PairIn] = Field(..., max_length=200)


@router.post("/check")
def run_check(body: CheckIn):
    return club_organiser.run_check(
        body.username, body.password, body.club_no, body.section_no, body.session_no,
    )


@router.get("/links")
def get_links(db: Session = Depends(get_db)):
    """The pairs already confirmed. Needs no Club Organiser sign-in."""
    return {"links": club_organiser_links.current_links(db)}


@router.post("/roster")
def read_roster(body: CheckIn, db: Session = Depends(get_db)):
    """Read the squad off a Club Organiser sheet and suggest who is who. Nothing is saved."""
    roster: list = []
    result = club_organiser.run_check(
        body.username, body.password, body.club_no, body.section_no, body.session_no, roster_out=roster,
    )
    if not result["ok"]:
        raise HTTPException(502, result["diagnosis"] or "Could not read the squad from Club Organiser.")
    return club_organiser_links.suggest(db, roster)


@router.post("/links")
def save_links(body: PairsIn, db: Session = Depends(get_db)):
    try:
        saved = club_organiser_links.save_links(db, [pair.model_dump() for pair in body.links])
    except LinkError as exc:
        raise HTTPException(400, str(exc))
    return {"saved": saved}


@router.delete("/links/{swimmer_id}")
def unlink(swimmer_id: int, db: Session = Depends(get_db)):
    if not club_organiser_links.unlink(db, swimmer_id):
        raise HTTPException(404, "That swimmer is not paired with Club Organiser.")
    return {"unlinked": True}
