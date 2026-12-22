"""The coach's side of swimmer sign-ins: invite (18+ only in the pilot), revoke,
and a read-only look at the goals the swimmer set for themselves."""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.auth_dep import preview_token
from backend.database import get_db
from backend.routers.me import own_goals
from backend.services import swimmer_side as side

router = APIRouter()


def _swimmer(db: DBSession, swimmer_id: int) -> models.Swimmer:
    sw = db.get(models.Swimmer, swimmer_id)
    if not sw:
        raise HTTPException(404, "Swimmer not found")
    return sw


def _live(db: DBSession, swimmer_id: int) -> list:
    return db.query(models.SwimmerAccess).filter(
        models.SwimmerAccess.swimmer_id == swimmer_id,
        models.SwimmerAccess.status != "revoked").order_by(models.SwimmerAccess.id.desc()).all()


def _iso(value):
    return value.isoformat() if value else None


@router.get("/{swimmer_id}")
def access_state(swimmer_id: int, db: DBSession = Depends(get_db)):
    sw = _swimmer(db, swimmer_id)
    ok, reason = side.eligibility(sw)
    live = _live(db, swimmer_id)
    a = live[0] if live else None
    accepted = None
    if a:
        row = db.query(models.SwimmerRulesAcceptance).filter_by(access_id=a.id, version=side.RULES_VERSION).first()
        accepted = _iso(row.accepted_at) if row else None
    return {
        "pilot_on": side.pilot_enabled(),
        "eligible": ok,
        "reason": reason,
        "age": side.age_on(sw.dob, date.today()),
        "access": {
            "id": a.id, "status": a.status, "pin_set": bool(a.pin_hash), "created_at": _iso(a.created_at),
            "last_seen": _iso(a.last_seen) if a.pin_hash else None, "rules_accepted_at": accepted,
        } if a else None,
        # What the swimmer set for themselves. Read-only here; anything held back as
        # reading like a message is left out.
        "own_goals": own_goals(db, swimmer_id, include_held=False),
    }


@router.post("/{swimmer_id}/invite")
def invite(swimmer_id: int, db: DBSession = Depends(get_db)):
    """A new invite link. Any earlier link for this swimmer stops working."""
    if not side.pilot_enabled():
        raise HTTPException(503, "The swimmer side is switched off on the server (SWIMMER_VIEW_PILOT).")
    sw = _swimmer(db, swimmer_id)
    ok, reason = side.eligibility(sw)
    if not ok:
        raise HTTPException(422, reason)
    now = datetime.now(timezone.utc)
    for a in _live(db, swimmer_id):
        a.status, a.revoked_at = "revoked", now
    raw, hashed = side.new_invite()
    db.add(models.SwimmerAccess(swimmer_id=swimmer_id, invite_hash=hashed))
    db.commit()
    return {"invite": raw}


@router.post("/{swimmer_id}/preview")
def preview(swimmer_id: int, db: DBSession = Depends(get_db)):
    """A read-only look at this swimmer's side, as they'd see it, for the coach to check.
    Lasts two hours; it can't change anything or see goal text held back."""
    _swimmer(db, swimmer_id)
    return {"token": preview_token(swimmer_id)}


@router.post("/{swimmer_id}/revoke")
def revoke(swimmer_id: int, db: DBSession = Depends(get_db)):
    _swimmer(db, swimmer_id)
    now = datetime.now(timezone.utc)
    live = _live(db, swimmer_id)
    for a in live:
        a.status, a.revoked_at = "revoked", now
    db.commit()
    return {"revoked": len(live)}
