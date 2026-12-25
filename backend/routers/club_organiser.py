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
from backend import models
from backend.services import club_organiser, club_organiser_links, club_organiser_slots, club_organiser_ticks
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


class SlotPairIn(BaseModel):
    pool_slot_id: int
    co_slot_id: str = Field(..., min_length=1, max_length=12, pattern=r"^\d+$")
    co_label: Optional[str] = Field(default=None, max_length=160)


class SlotPairsIn(BaseModel):
    slots: list[SlotPairIn] = Field(..., max_length=60)


@router.get("/slots")
def get_slots(db: Session = Depends(get_db)):
    """The timetable slots already paired with Club Organiser's. Needs no sign-in."""
    return {"slots": club_organiser_slots.current_slots(db)}


@router.post("/slots/read")
def read_slots(body: CheckIn, db: Session = Depends(get_db)):
    """Read Club Organiser's weekly slots and suggest which is which. Nothing is saved."""
    sessions: list = []
    result = club_organiser.run_check(
        body.username, body.password, body.club_no, body.section_no, body.session_no, sessions_out=sessions,
    )
    # The slots come from the session list, so a sheet that would not open does not matter here.
    if not sessions:
        raise HTTPException(502, result["diagnosis"] or "Could not read the sessions from Club Organiser.")
    return club_organiser_slots.suggest(db, club_organiser.slots_from_sessions(sessions))


@router.post("/slots")
def save_slots(body: SlotPairsIn, db: Session = Depends(get_db)):
    try:
        saved = club_organiser_slots.save_slots(db, [pair.model_dump() for pair in body.slots])
    except LinkError as exc:
        raise HTTPException(400, str(exc))
    return {"saved": saved}


@router.delete("/slots/{pool_slot_id}")
def unlink_slot(pool_slot_id: int, db: Session = Depends(get_db)):
    if not club_organiser_slots.unlink(db, pool_slot_id):
        raise HTTPException(404, "That timetable slot is not paired with Club Organiser.")
    return {"unlinked": True}


class ProveIn(CheckIn):
    swimmer_id: int
    session_no: str = Field(..., max_length=40, pattern=r"^\d+,\d{4}-\d{2}-\d{2}$")


@router.post("/prove")
def prove_tick(body: ProveIn, db: Session = Depends(get_db)):
    """Tick one paired swimmer on one session, confirm it, untick, confirm it, and leave it as it was.

    Writes to Club Organiser, but only that one box, and puts it back. The username and
    password are used for this one request and dropped.
    """
    link = db.query(models.ClubOrganiserLink).filter(models.ClubOrganiserLink.swimmer_id == body.swimmer_id).first()
    if not link:
        raise HTTPException(400, "That swimmer is not paired with Club Organiser yet.")
    site = club_organiser_ticks.Site(body.username, body.password, body.club_no, body.section_no)
    return club_organiser_ticks.prove_tick(site, body.session_no, link.co_user_id)
