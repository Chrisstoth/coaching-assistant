"""The coach's side of land coaches: add the club's own, accept the ones swimmers ask for,
see everything they set, pause it, and stop anyone (docs/design/swimmer-view.md)."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.database import get_db
from backend.services import current_notes
from backend.services import land_coaches as LC
from backend.services import swimmer_land as L
from backend.services import swimmer_notes as N
from backend.services import swimmer_side as side
from backend.services import terms

router = APIRouter()


@router.get("/terms")
def the_terms(db: DBSession = Depends(get_db)):
    row = terms.accepted(db, "coach")
    return {**terms.text("coach"), "accepted_at": N.iso(row.accepted_at) if row else None}


class Accept(BaseModel):
    version: str


@router.post("/terms/accept")
def accept_terms(body: Accept, db: DBSession = Depends(get_db)):
    if body.version != terms.VERSION:
        raise HTTPException(409, "The terms have changed. Refresh the page and read the new ones.")
    terms.accept(db, "coach")
    return {"ok": True}


def _all(db: DBSession) -> list:
    """Everyone with a working sign-in, or a link waiting, and whose swimmers they are."""
    out = []
    for c in db.query(models.LandCoach).filter(models.LandCoach.status != "revoked").order_by(
            models.LandCoach.kind, models.LandCoach.name).all():
        links = db.query(models.LandCoachLink, models.Swimmer).join(
            models.Swimmer, models.Swimmer.id == models.LandCoachLink.swimmer_id).filter(
            models.LandCoachLink.land_coach_id == c.id, models.LandCoachLink.swimmer_at.isnot(None)).order_by(
            models.Swimmer.name).all()
        agreed = terms.accepted(db, "land_coach", c.id)
        out.append({
            "id": c.id, "name": c.name, "kind": c.kind, "status": c.status, "signed_in": bool(c.pin_hash),
            "last_seen": N.iso(c.last_seen), "terms_at": N.iso(agreed.accepted_at) if agreed else None,
            "swimmers": [{"id": sw.id, "name": sw.name, "active": LC.link_on(link, sw)} for link, sw in links],
        })
    return out


@router.get("")
def everyone(db: DBSession = Depends(get_db)):
    return {"pilot_on": side.pilot_enabled(), "land_coaches": _all(db)}


class New(BaseModel):
    name: Optional[str] = None


@router.post("", status_code=201)
def add_club_land_coach(body: New, db: DBSession = Depends(get_db)):
    """The club's own. Swimmers can then pick them from a list: adding one opens nothing."""
    if not side.pilot_enabled():
        raise HTTPException(503, "The swimmer side is switched off on the server (SWIMMER_VIEW_PILOT).")
    if not terms.accepted(db, "coach"):
        raise HTTPException(409, "terms")
    coach, invite = LC.new_coach(db, body.name, "club")
    db.commit()
    return {"id": coach.id, "name": coach.name, "invite": invite, "land_coaches": _all(db)}


def _coach(db: DBSession, coach_id: int) -> models.LandCoach:
    coach = db.get(models.LandCoach, coach_id)
    if not coach or coach.status == "revoked":
        raise HTTPException(404, "That land coach has already been stopped.")
    return coach


@router.post("/{coach_id}/new-link")
def new_link(coach_id: int, db: DBSession = Depends(get_db)):
    """For a lost link, a forgotten PIN or one that locked. The old one stops working."""
    coach = _coach(db, coach_id)
    invite = LC.fresh_invite(coach)
    db.commit()
    return {"id": coach.id, "name": coach.name, "invite": invite, "land_coaches": _all(db)}


@router.post("/{coach_id}/revoke")
def revoke(coach_id: int, db: DBSession = Depends(get_db)):
    LC.revoke(db, _coach(db, coach_id))
    db.commit()
    return {"land_coaches": _all(db)}


# ---------------------------------------------------------------- one swimmer's

def _for_swimmer(db: DBSession, sw: models.Swimmer) -> dict:
    links = LC.links_for(db, sw.id)
    notes = current_notes.active_notes(db, [sw.id])
    suggested = db.query(models.SwimmerOwnGoal).filter_by(swimmer_id=sw.id, status="suggested").count()
    return {
        "links": [{**LC.link_out(link, c, sw), "shown_note_ids": link.shown_note_ids or []} for link, c in links],
        "notes": [{"id": n.id, "kind": n.kind, "title": n.title, "impact": n.impact} for n in notes],
        "sets": [LC.set_out(s, c) for s, c in LC.sets_for(db, sw.id, limit=30)],
        "suggested": suggested,
        "terms_accepted": bool(terms.accepted(db, "coach")),
        "options": L.options(),
    }


@router.get("/swimmer/{swimmer_id}")
def for_swimmer(swimmer_id: int, db: DBSession = Depends(get_db)):
    sw = db.get(models.Swimmer, swimmer_id)
    if not sw:
        raise HTTPException(404, "Swimmer not found")
    return _for_swimmer(db, sw)


def _link(db: DBSession, link_id: int) -> tuple:
    link = db.get(models.LandCoachLink, link_id)
    if not link or not link.swimmer_at:
        raise HTTPException(404, "The swimmer has stopped this one.")
    return link, db.get(models.Swimmer, link.swimmer_id)


@router.post("/links/{link_id}/accept")
def accept(link_id: int, db: DBSession = Depends(get_db)):
    link, sw = _link(db, link_id)
    LC.accept(db, link)
    db.commit()
    return _for_swimmer(db, sw)


@router.post("/links/{link_id}/stop")
def stop(link_id: int, db: DBSession = Depends(get_db)):
    link, sw = _link(db, link_id)
    LC.stop(db, link, "coach")
    db.commit()
    return _for_swimmer(db, sw)


class Shown(BaseModel):
    note_ids: List[int]


@router.put("/links/{link_id}/notes")
def show_notes(link_id: int, body: Shown, db: DBSession = Depends(get_db)):
    """Which right-now notes (an injury, an illness) this land coach may see. None unless picked."""
    link, sw = _link(db, link_id)
    theirs = {n.id for n in current_notes.active_notes(db, [sw.id])}
    link.shown_note_ids = [i for i in dict.fromkeys(body.note_ids) if i in theirs] or None
    db.commit()
    return _for_swimmer(db, sw)


class Pause(BaseModel):
    on: bool


@router.post("/sets/{set_id}/pause")
def pause(set_id: int, body: Pause, db: DBSession = Depends(get_db)):
    """Takes it off the swimmer's list, or puts it back. The land coach sees that it's paused."""
    row = db.get(models.LandSetSession, set_id)
    if not row or row.status != "open":
        raise HTTPException(409, "They've already done or skipped this one.")
    row.paused = body.on
    sw = db.get(models.Swimmer, row.swimmer_id)
    L.sync_plan(db, sw)
    db.commit()
    return _for_swimmer(db, sw)
