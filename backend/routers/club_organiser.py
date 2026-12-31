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
from backend.services import (
    ai_operations, club_organiser, club_organiser_connection, club_organiser_import, club_organiser_links,
    club_organiser_send, club_organiser_slots, club_organiser_ticks,
)
from backend.services.club_organiser_links import LinkError

router = APIRouter()


def _login(body, db: Session) -> dict:
    """The sign-in typed on the page, else the stored one."""
    if body.username and body.password:
        return {"username": body.username.strip(), "password": body.password,
                "club_no": body.club_no, "section_no": body.section_no}
    stored = club_organiser_connection.credentials(db)
    if not stored:
        raise HTTPException(400, "Type your Club Organiser username and password, or connect them in Settings first.")
    if stored["status"] == "refused":
        raise HTTPException(409, "Club Organiser refused the saved sign-in. Reconnect it first.")
    return stored


class CheckIn(BaseModel):
    # Left out when a login is stored: the server then uses that one.
    username: Optional[str] = Field(default=None, max_length=120)
    password: Optional[str] = Field(default=None, max_length=200, repr=False)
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
def run_check(body: CheckIn, db: Session = Depends(get_db)):
    login = _login(body, db)
    return club_organiser.run_check(
        login["username"], login["password"], login["club_no"], login["section_no"], body.session_no,
    )


@router.get("/links")
def get_links(db: Session = Depends(get_db)):
    """The pairs already confirmed. Needs no Club Organiser sign-in."""
    return {"links": club_organiser_links.current_links(db)}


@router.post("/roster")
def read_roster(body: CheckIn, db: Session = Depends(get_db)):
    """Read the squad off a Club Organiser sheet and suggest who is who. Nothing is saved."""
    roster: list = []
    login = _login(body, db)
    result = club_organiser.run_check(
        login["username"], login["password"], login["club_no"], login["section_no"], body.session_no, roster_out=roster,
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
    login = _login(body, db)
    result = club_organiser.run_check(
        login["username"], login["password"], login["club_no"], login["section_no"], body.session_no, sessions_out=sessions,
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
    login = _login(body, db)
    site = club_organiser_ticks.Site(login["username"], login["password"], login["club_no"], login["section_no"])
    return club_organiser_ticks.prove_tick(site, body.session_no, link.co_user_id)


# ---------------------------------------------------------------------------
# The stored sign-in, and what happened to each register sent
# ---------------------------------------------------------------------------

class ConnectIn(BaseModel):
    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=200, repr=False)
    club_no: str = Field(default=club_organiser.DEFAULT_CLUB_NO, max_length=12, pattern=r"^\d+$")
    section_no: str = Field(default=club_organiser.DEFAULT_SECTION_NO, max_length=12, pattern=r"^\d+$")


@router.get("/connection")
def get_connection(db: Session = Depends(get_db)):
    """Whether a login is stored, and who for. Never the password."""
    return club_organiser_connection.status(db)


@router.put("/connection")
def connect(body: ConnectIn, db: Session = Depends(get_db)):
    """Check the sign-in works, and only then keep it (encrypted)."""
    try:
        return club_organiser_connection.connect(db, body.username.strip(), body.password, body.club_no, body.section_no)
    except club_organiser_connection.ConnectionError_ as exc:
        raise HTTPException(400, str(exc))


@router.delete("/connection")
def disconnect(db: Session = Depends(get_db)):
    club_organiser_connection.disconnect(db)
    return {"connected": False}


@router.get("/sends")
def recent_sends(db: Session = Depends(get_db)):
    rows = (db.query(models.ClubOrganiserSend).order_by(models.ClubOrganiserSend.updated_at.desc()).limit(15).all())
    out = []
    for row in rows:
        names = {s.id: s.name for s in db.query(models.Swimmer).filter(models.Swimmer.id.in_(
            [f.get("swimmer_id") for f in (row.detail or {}).get("failed", [])] + list((row.detail or {}).get("unpaired", []))
        )).all()} if row.detail else {}
        item = club_organiser_send.send_out(row)
        detail = item["detail"]
        item["failed"] = [{"swimmer_name": names.get(f.get("swimmer_id"), "Unknown"), "reason": f["reason"]}
                          for f in detail.get("failed", [])]
        item["unpaired_names"] = [names.get(i, "Unknown") for i in detail.get("unpaired", [])]
        item["detail"] = {k: v for k, v in detail.items() if k in ("ticked", "unticked", "already_right")}
        item["session_title"] = row.session.title if row.session else None
        item["session_date"] = row.session.date if row.session else None
        out.append(item)
    return out


@router.get("/sends/{session_id}")
def get_send(session_id: int, db: Session = Depends(get_db)):
    row = db.query(models.ClubOrganiserSend).filter(models.ClubOrganiserSend.session_id == session_id).first()
    return club_organiser_send.send_out(row)


@router.post("/sends/{session_id}/retry")
def retry_send(session_id: int, db: Session = Depends(get_db)):
    """Send this session's register again (the coach asked)."""
    from backend.services import club_hub_registers
    result = club_hub_registers.requeue(db, session_id, enqueue=ai_operations.enqueue_operation)
    if result is None:
        result = club_organiser_send.requeue(db, session_id, enqueue=ai_operations.enqueue_operation)
    if result is None:
        raise HTTPException(404, "That session was not found, or no Club Organiser login is stored.")
    return result


@router.post("/register/{session_id}/read")
def read_register(session_id: int, auto: bool = False, db: Session = Depends(get_db)):
    """Who is ticked on Club Organiser for a session that has happened. Changes nothing, here or there.

    `auto` is the register reading Club Organiser by itself as it opens. With the club hub in use that is not done:
    the hub checks Club Organiser that evening, a week on and four weeks on, and its changes come here anyway.
    The coach can still ask for a read."""
    session = db.query(models.Session).filter(models.Session.id == session_id).first()
    if not session:
        raise HTTPException(404, "Session not found.")
    if auto:
        from backend.services import club_hub
        if club_hub.in_use(db):
            raise HTTPException(409, "The club hub keeps this register in step with Club Organiser.")
    try:
        return club_organiser_import.read_register(db, session)
    except club_organiser_import.ImportProblem as exc:
        raise HTTPException(exc.status, str(exc))
