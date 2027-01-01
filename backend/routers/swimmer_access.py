"""The coach's side of swimmer sign-ins: invite (18+ only in the pilot), revoke,
and a read-only look at the goals the swimmer set for themselves."""
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.auth_dep import preview_token
from backend.database import get_db
from backend.routers.me import meet_plans, own_goals
from backend.services import attendance_timeline as attendance_timeline_service
from backend.services import land_coaches, swimmer_land
from backend.services import swimmer_notes as notes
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


def _status(a) -> str:
    if a is None:
        return "none"
    if a.status == "locked":
        return "locked"
    return "signed_in" if a.pin_hash else "link"


@router.get("")
def squad(db: DBSession = Depends(get_db)):
    """Every current swimmer who can have a sign-in, and where each one is up to,
    plus those who would be old enough if their date of birth were filled in."""
    today = date.today()
    rows, no_dob = [], []
    for sw in db.query(models.Swimmer).filter(models.Swimmer.active.is_(True)).order_by(models.Swimmer.name).all():
        ok, _ = side.eligibility(sw, today)
        live = _live(db, sw.id)
        a = live[0] if live else None
        if not ok and a is None:
            if sw.dob is None and (sw.status or "active") in {"active", "injury", "sabbatical"}:
                no_dob.append({"id": sw.id, "name": sw.name})
            continue
        sharing = notes.sharing_state(db, sw)
        rows.append({
            "id": sw.id, "name": sw.name, "age": side.age_on(sw.dob, today), "eligible": ok,
            "status": _status(a), "created_at": _iso(a.created_at) if a else None,
            "last_seen": _iso(a.last_seen) if a and a.pin_hash else None,
            # Turned on by the swimmer, waiting for the coach to accept on their page
            "sharing_waiting": [s["label"] for s in sharing.values() if s["swimmer_at"] and not s["coach_at"]]
            + [f"Land coach {c.name}" for link, c in land_coaches.links_for(db, sw.id) if not link.coach_at],
        })
    return {"pilot_on": side.pilot_enabled(), "swimmers": rows, "no_dob": no_dob}


class Many(BaseModel):
    swimmer_ids: Optional[list[int]] = None


@router.post("/invite-all")
def invite_all(body: Many, db: DBSession = Depends(get_db)):
    """Links for every eligible swimmer who hasn't got one (or only those picked).
    Never replaces a link someone already has: that stays a one-at-a-time choice."""
    if not side.pilot_enabled():
        raise HTTPException(503, "The swimmer side is switched off on the server (SWIMMER_VIEW_PILOT).")
    q = db.query(models.Swimmer).filter(models.Swimmer.active.is_(True))
    if body.swimmer_ids is not None:
        q = q.filter(models.Swimmer.id.in_(body.swimmer_ids))
    made = []
    for sw in q.order_by(models.Swimmer.name).all():
        if not side.eligibility(sw)[0] or _live(db, sw.id):
            continue
        raw, hashed = side.new_invite()
        db.add(models.SwimmerAccess(swimmer_id=sw.id, invite_hash=hashed))
        made.append({"id": sw.id, "name": sw.name, "invite": raw})
    db.commit()
    return {"made": made}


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
        # Sharing agreements, and what the swimmer chose to share while one was on.
        "sharing": notes.sharing_state(db, sw),
        "shared": notes.shared_with_coach(db, swimmer_id),
    }


@router.get("/{swimmer_id}/meet-plans")
def their_meet_plans(swimmer_id: int, db: DBSession = Depends(get_db)):
    """The galas the swimmer put themselves down for (going, their own A / B / C,
    the events they mean to swim). For the coach to see, not change."""
    _swimmer(db, swimmer_id)
    return {"plans": [{"meet_id": k, **v} for k, v in meet_plans(db, swimmer_id).items()]}


@router.get("/{swimmer_id}/land")
def their_land_training(swimmer_id: int, db: DBSession = Depends(get_db)):
    """The land training the swimmer shared, as it was when they shared it. Read-only."""
    sharing = notes.sharing_state(db, _swimmer(db, swimmer_id))
    return {"active": sharing["land"]["active"], "staff_active": sharing["land_ai"]["active"],
            "overview": swimmer_land.coach_overview(db, swimmer_id, date.today()) if sharing["land"]["active"] else None,
            "sessions": swimmer_land.shared_with_coach(db, swimmer_id), "options": swimmer_land.options()}


@router.get("/{swimmer_id}/attendance-timeline")
def attendance_timeline(swimmer_id: int, date_from: Optional[date] = None, date_to: Optional[date] = None,
                        db: DBSession = Depends(get_db)):
    """The swimmer's season day by day: pool register, land training and their galas. Land is
    only what the swimmer shared with the coach (and only while that sharing is on)."""
    sw = _swimmer(db, swimmer_id)
    shared = notes.sharing_state(db, sw)["land"]["active"]
    land = [{"date": date.fromisoformat(c["date"]), "part": c.get("part"), "kind": c.get("kind"),
             "minutes": c.get("minutes")}
            for c in swimmer_land.shared_with_coach(db, swimmer_id, limit=None)] if shared else None
    return attendance_timeline_service.build(db, swimmer_id, land=land, date_from=date_from, date_to=date_to)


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


class Switch(BaseModel):
    on: bool


@router.post("/{swimmer_id}/sharing/{kind}")
def sharing(swimmer_id: int, kind: str, body: Switch, db: DBSession = Depends(get_db)):
    """The coach accepts what the swimmer turned on (and, for under-18s, a parent
    agreed to), or stops it. Stopping needs everyone to agree again to restart."""
    return {"sharing": notes.set_sharing(db, _swimmer(db, swimmer_id), kind, "coach", body.on)}


@router.post("/{swimmer_id}/revoke")
def revoke(swimmer_id: int, db: DBSession = Depends(get_db)):
    _swimmer(db, swimmer_id)
    now = datetime.now(timezone.utc)
    live = _live(db, swimmer_id)
    for a in live:
        a.status, a.revoked_at = "revoked", now
    db.commit()
    return {"revoked": len(live)}
