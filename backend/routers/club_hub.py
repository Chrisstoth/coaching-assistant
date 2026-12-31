"""Pairing the swimmers here with the club hub's list (Settings > Club hub).

The hub owns the club list. Reading it suggests who is who; only the pairs the
coach confirms are saved (the hub's ID and the name it carried).
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend import models
from backend.services import club_hub

router = APIRouter()


class PairIn(BaseModel):
    swimmer_id: int
    hub_id: str = Field(..., min_length=1, max_length=16, pattern=r"^(\d{1,12}|T\d{4,})$")
    hub_name: Optional[str] = Field(default=None, max_length=120)


class PairsIn(BaseModel):
    links: list[PairIn] = Field(..., max_length=500)


@router.get("/status")
def status(db: Session = Depends(get_db)):
    """Whether the hub is connected, and what is paired. Does not call the hub."""
    return {"configured": club_hub.configured(), "hub_url": club_hub.HUB_URL, "links": club_hub.current_links(db),
            "last_read": club_hub.last_read(), "changes": club_hub.recent_changes(db),
            "squads": sorted(club_hub.coach_squads(db))}


@router.post("/read")
def read(db: Session = Depends(get_db)):
    """Read the hub's swimmers and suggest who is who. Pairs are only saved when confirmed; swimmers already paired get the hub's details."""
    try:
        hub = club_hub.read_swimmers()
    except club_hub.HubError as exc:
        raise HTTPException(exc.status or 502, str(exc))
    result = club_hub.suggest(db, hub)
    result["brought_in"] = club_hub.bring_in(db, hub)["changed"]
    return result


@router.post("/check")
def check(db: Session = Depends(get_db)):
    """Called as the register, the swimmer list or a swimmer opens: reads the hub unless it was read moments ago."""
    from backend.services import club_hub_results
    club_hub_results.check(db)          # new results too, in the background
    return club_hub.check(db)


class VisitorIn(BaseModel):
    hub_id: str = Field(..., min_length=1, max_length=16, pattern=r"^(\d{1,12}|T\d{4,})$")


@router.get("/visitors")
def visitors(db: Session = Depends(get_db)):
    """Who could visit a session: the club's active swimmers from the hub, not in the squad here."""
    try:
        return {"visitors": club_hub.visitor_choices(db)}
    except club_hub.HubError as exc:
        raise HTTPException(exc.status or 502, str(exc))


@router.post("/visitors")
def add_visitor(body: VisitorIn, db: Session = Depends(get_db)):
    """A visitor for a register: the swimmer here for them (added as a visitor, paired, if new)."""
    try:
        s = club_hub.add_visitor(db, body.hub_id)
    except club_hub.HubError as exc:
        raise HTTPException(exc.status or 502, str(exc))
    return {"swimmer_id": s.id, "swimmer_name": s.name, "squad": s.squad, "visitor": s.status == "visitor"}


class AskIn(BaseModel):
    swimmer_id: int
    kind: str = Field(..., pattern=r"^(move|leave)$")
    squad: Optional[str] = Field(default=None, max_length=80)
    effective: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    reason: Optional[str] = Field(default=None, pattern=r"^(progression|choice|other)?$")
    note: Optional[str] = Field(default=None, max_length=500)


class DismissIn(BaseModel):
    kind: str = Field(..., pattern=r"^(change|request)$")
    id: int


@router.get("/squads")
def squads(db: Session = Depends(get_db)):
    """The club's squads, to ask for a move to."""
    try:
        return {"squads": club_hub.hub_squads(db)}
    except club_hub.HubError as exc:
        raise HTTPException(exc.status or 502, str(exc))


@router.post("/requests")
def ask(body: AskIn, db: Session = Depends(get_db)):
    """Ask the hub's leadership: move this swimmer to another squad, or record that they have left the club."""
    swimmer = db.get(models.Swimmer, body.swimmer_id)
    if not swimmer:
        raise HTTPException(404, "Swimmer not found.")
    try:
        row = club_hub.ask(db, swimmer, body.kind, body.squad, body.effective, body.note, body.reason)
    except club_hub.HubError as exc:
        status = exc.status or 502
        raise HTTPException(status if status in (400, 409) else 502, str(exc))
    return club_hub.request_out(row)


@router.post("/requests/{request_id}/withdraw")
def withdraw(request_id: int, db: Session = Depends(get_db)):
    try:
        club_hub.withdraw(db, request_id)
    except club_hub.HubError as exc:
        status = exc.status or 502
        raise HTTPException(status if status in (400, 409) else 502, str(exc))
    return {"withdrawn": True}


@router.get("/notices")
def notices(db: Session = Depends(get_db)):
    """For the home page: new swimmers to put in a group, who has left or moved, and what leadership decided."""
    return {"notices": club_hub.notices(db)}


@router.post("/notices/dismiss")
def dismiss(body: DismissIn, db: Session = Depends(get_db)):
    if not club_hub.dismiss(db, body.kind, body.id):
        raise HTTPException(404, "That notice is not there.")
    return {"dismissed": True}


@router.post("/refresh")
def refresh(db: Session = Depends(get_db)):
    """Bring the hub's name, date of birth, F/M, squad and status in over every paired swimmer now."""
    try:
        return club_hub.refresh(db)
    except club_hub.HubError as exc:
        raise HTTPException(exc.status or 502, str(exc))


@router.post("/links")
def save_links(body: PairsIn, db: Session = Depends(get_db)):
    try:
        saved = club_hub.save_links(db, [pair.model_dump() for pair in body.links])
    except club_hub.LinkError as exc:
        raise HTTPException(400, str(exc))
    try:
        brought_in = club_hub.refresh(db)["changed"]
    except club_hub.HubError:
        brought_in = None      # paired anyway; the next read brings the details in
    return {"saved": saved, "brought_in": brought_in}


@router.delete("/links/{swimmer_id}")
def unlink(swimmer_id: int, db: Session = Depends(get_db)):
    if not club_hub.unlink(db, swimmer_id):
        raise HTTPException(404, "That swimmer is not paired with the club hub.")
    return {"unlinked": True}
