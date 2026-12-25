"""Land coaches: people who set land training for swimmers who asked for them
(docs/design/swimmer-view.md, Land coaches).

Access belongs to the swimmer. The club's land coach and a completely personal one
work the same way: they see one swimmer at a time, only while the swimmer, a parent
(under 18s) and the coach all agree, and it ends the moment anyone stops it. There are
no messages: what they write is a session or a goal, checked like everything else that
crosses, and the swimmer's coach sees all of it.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import swimmer_land as L
from backend.services import swimmer_notes as N
from backend.services import swimmer_side as side
from backend.services import terms

MAX_LINKS = 4             # land coaches one swimmer can have at a time
MAX_OPEN = 40             # sessions waiting to be done, from one land coach for one swimmer
AHEAD_DAYS = 120
NOTE_LIMIT = 280


def _aware(at: Optional[datetime]) -> Optional[datetime]:
    return at.replace(tzinfo=timezone.utc) if at is not None and at.tzinfo is None else at


# ---------------------------------------------------------------- who they are

def new_coach(db: DBSession, name: Optional[str], kind: str) -> tuple:
    """(the land coach, their invite: shown once)."""
    name = N.tidy(name, 60, "the name")
    if not name:
        raise HTTPException(422, "Put their name first.")
    if side.message_check(name):
        raise HTTPException(422, "Just their name, please.")
    raw, hashed = side.new_invite()
    coach = models.LandCoach(name=name, kind=kind, invite_hash=hashed)
    db.add(coach)
    db.flush()
    return coach, raw


def fresh_invite(coach: models.LandCoach) -> str:
    """A new link and PIN for the same person. Their old one stops working."""
    raw, coach.invite_hash = side.new_invite()
    coach.pin_hash, coach.failed_pins, coach.status = None, 0, "active"
    return raw


# ---------------------------------------------------------------- the agreement

def link_on(link: models.LandCoachLink, swimmer: models.Swimmer) -> bool:
    return bool(link.swimmer_at and link.coach_at and (link.parent_at or not N.needs_parent(swimmer)))


def link_out(link: models.LandCoachLink, coach: models.LandCoach, swimmer: models.Swimmer) -> dict:
    return {
        "id": link.id, "land_coach_id": coach.id, "name": coach.name, "kind": coach.kind,
        "swimmer_at": N.iso(link.swimmer_at), "parent_at": N.iso(link.parent_at), "coach_at": N.iso(link.coach_at),
        "needs_parent": N.needs_parent(swimmer), "active": link_on(link, swimmer),
        "signed_in": bool(coach.pin_hash), "locked": coach.status == "locked",
    }


def links_for(db: DBSession, swimmer_id: int) -> list:
    """(link, land coach) for each one this swimmer has asked for, accepted or not."""
    return db.query(models.LandCoachLink, models.LandCoach).join(
        models.LandCoach, models.LandCoach.id == models.LandCoachLink.land_coach_id).filter(
        models.LandCoachLink.swimmer_id == swimmer_id, models.LandCoachLink.swimmer_at.isnot(None),
        models.LandCoach.status != "revoked").order_by(models.LandCoachLink.id).all()


def active_for(db: DBSession, swimmer: models.Swimmer) -> list:
    return [(link, coach) for link, coach in links_for(db, swimmer.id) if link_on(link, swimmer)]


def _log(db: DBSession, link: models.LandCoachLink, who: str, action: str) -> None:
    db.add(models.SwimmerSharingEvent(swimmer_id=link.swimmer_id, kind=f"land_coach:{link.land_coach_id}",
                                      who=who, action=action))


def _open_link(db: DBSession, coach: models.LandCoach, swimmer_id: int) -> models.LandCoachLink:
    """The swimmer's half, starting now. Everyone else has to agree afresh."""
    link = db.query(models.LandCoachLink).filter_by(land_coach_id=coach.id, swimmer_id=swimmer_id).first()
    if link is None:
        link = models.LandCoachLink(land_coach_id=coach.id, swimmer_id=swimmer_id)
        db.add(link)
    if not link.swimmer_at:
        link.swimmer_at, link.parent_at, link.coach_at, link.shown_note_ids = N.now(), None, None, None
        db.flush()
        _log(db, link, "swimmer", "on")
    return link


def ask_for(db: DBSession, swimmer: models.Swimmer, coach: models.LandCoach) -> models.LandCoachLink:
    if len(links_for(db, swimmer.id)) >= MAX_LINKS:
        raise HTTPException(422, f"You can have {MAX_LINKS} land coaches at once. Stop one first.")
    return _open_link(db, coach, swimmer.id)


def accept(db: DBSession, link: models.LandCoachLink) -> None:
    """The coach's half."""
    if not terms.accepted(db, "coach"):
        raise HTTPException(409, "terms")
    if not link.swimmer_at:
        raise HTTPException(409, "The swimmer hasn't asked for this, so there's nothing to accept.")
    if not link.coach_at:
        link.coach_at = N.now()
        _log(db, link, "coach", "on")


def stop(db: DBSession, link: models.LandCoachLink, who: str) -> None:
    """Ends it now. What they'd set and the swimmer hadn't done goes too; what was done
    stays as a record. A personal land coach left with nobody has no sign-in left."""
    coach = db.get(models.LandCoach, link.land_coach_id)
    link.swimmer_at = link.parent_at = link.coach_at = link.shown_note_ids = None
    _log(db, link, who, "off")
    db.query(models.LandSetSession).filter(
        models.LandSetSession.land_coach_id == coach.id, models.LandSetSession.swimmer_id == link.swimmer_id,
        models.LandSetSession.status == "open").delete(synchronize_session=False)
    db.query(models.SwimmerOwnGoal).filter(
        models.SwimmerOwnGoal.swimmer_id == link.swimmer_id, models.SwimmerOwnGoal.suggested_by == coach.id,
        models.SwimmerOwnGoal.status == "suggested").delete(synchronize_session=False)
    db.flush()
    if coach.kind == "personal" and not db.query(models.LandCoachLink).filter(
            models.LandCoachLink.land_coach_id == coach.id, models.LandCoachLink.swimmer_at.isnot(None)).first():
        coach.status = "revoked"
    L.sync_plan(db, db.get(models.Swimmer, link.swimmer_id))


def revoke(db: DBSession, coach: models.LandCoach) -> None:
    """Stops their sign-in and every swimmer they had."""
    for link in db.query(models.LandCoachLink).filter(
            models.LandCoachLink.land_coach_id == coach.id, models.LandCoachLink.swimmer_at.isnot(None)).all():
        stop(db, link, "coach")
    coach.status = "revoked"


def join(db: DBSession, mine: models.LandCoach, other: models.LandCoach) -> int:
    """Another swimmer's link, opened by someone who already has a sign-in: it moves onto
    the one they have. The coach is asked again, since it was another name they saw."""
    if other.id == mine.id:
        return 0
    if other.pin_hash or other.status != "active" or other.kind != "personal":
        raise HTTPException(409, "That link belongs to a different sign-in.")
    moved = 0
    for link in db.query(models.LandCoachLink).filter_by(land_coach_id=other.id).all():
        if link.swimmer_at:
            _open_link(db, mine, link.swimmer_id)
            moved += 1
        db.delete(link)
    other.status = "revoked"
    return moved


# ---------------------------------------------------------------- what they can see

def since(link: models.LandCoachLink) -> datetime:
    return _aware(link.swimmer_at).replace(microsecond=0)


def can_see(link: models.LandCoachLink, row: models.SwimmerLandSession) -> bool:
    """Logged since the swimmer agreed, and neither "just for me" nor held back."""
    return bool(not row.private and not row.held and row.created_at and _aware(row.created_at) >= since(link))


def visible_rows(db: DBSession, link: models.LandCoachLink) -> list:
    return [r for r in L.rows_for(db, link.swimmer_id) if can_see(link, r)]


def pool_energy(db: DBSession, link: models.LandCoachLink, session_ids: list) -> dict:
    """Energy before and after a swim, as they rated it since they agreed. Only those two
    numbers: the rest of the assessment and its words are for the swimmer and their coach."""
    out = {}
    if session_ids:
        for n in db.query(models.SwimmerNote).filter(
                models.SwimmerNote.swimmer_id == link.swimmer_id, models.SwimmerNote.deleted_at.is_(None),
                models.SwimmerNote.private.is_(False), models.SwimmerNote.held.is_(False),
                models.SwimmerNote.subject_key.in_([f"session:{i}" for i in session_ids])).order_by(models.SwimmerNote.id):
            if n.ratings and n.created_at and _aware(n.created_at) >= since(link):
                got = {k: n.ratings[k] for k in ("energy_before", "energy_after") if n.ratings.get(k)}
                if got:
                    out[int(n.subject_key.split(":")[1])] = got
    return out


# ---------------------------------------------------------------- the sessions they set

def parse_set(body: dict, today: Optional[date] = None) -> dict:
    today = today or date.today()
    day = body.get("date")
    if day and not today - timedelta(days=1) <= day <= today + timedelta(days=AHEAD_DAYS):
        raise HTTPException(422, "Pick a day from today on, up to four months ahead.")
    kind = body.get("kind")
    if kind not in L.KINDS:
        raise HTTPException(422, "Pick what kind of session it is.")
    out = {
        "date": day, "kind": kind, "title": N.tidy(body.get("title"), 60, "the name") or L.KINDS[kind],
        "minutes": L.parse_minutes(body.get("minutes")), "exercises": L.parse_exercises(body.get("exercises"), planned=True),
        "note": N.tidy(body.get("note"), NOTE_LIMIT, "the note"),
    }
    if not out["exercises"] and not out["note"]:
        raise HTTPException(422, "Add an exercise, or a line on what to do.")
    return out


def check_words(db: DBSession, coach: models.LandCoach, swimmer_ids: list, *words) -> None:
    """Nothing that reads like a message leaves a land coach. It's refused, and logged."""
    text = " · ".join(w for w in words if w)
    reasons = []
    for swimmer_id in swimmer_ids:
        reasons = side.hold_if_needed(db, text, f"land_coach:{coach.id}", swimmer_id, None)
    if reasons:
        db.commit()
        raise HTTPException(422, f"Not sent: it has {', '.join(reasons)}. Keep it to the training, and talk face to face.")


def set_words(values: dict) -> list:
    return [values["title"], values["note"], *(e["name"] for e in values["exercises"])]


def set_out(row: models.LandSetSession, coach: models.LandCoach, done: Optional[dict] = None) -> dict:
    return {
        "id": row.id, "by": coach.name, "land_coach_id": coach.id, "date": str(row.date) if row.date else None,
        "title": row.title, "kind": row.kind, "minutes": row.minutes, "exercises": row.exercises or [], "note": row.note,
        "status": row.status, "paused": row.paused, "done_at": N.iso(row.done_at), "done": done,
    }


def sets_for(db: DBSession, swimmer_id: int, coach_ids: Optional[list] = None, limit: int = 60) -> list:
    """(set, land coach): the ones to do first, by day, then what's been done, latest first."""
    q = db.query(models.LandSetSession, models.LandCoach).join(
        models.LandCoach, models.LandCoach.id == models.LandSetSession.land_coach_id).filter(
        models.LandSetSession.swimmer_id == swimmer_id)
    if coach_ids is not None:
        q = q.filter(models.LandSetSession.land_coach_id.in_(coach_ids))
    rows = q.all()
    todo = sorted((r for r in rows if r[0].status == "open"), key=lambda r: (r[0].date or date.max, r[0].id))
    past = sorted((r for r in rows if r[0].status != "open"), key=lambda r: r[0].id, reverse=True)
    return todo + past[:max(0, limit - len(todo))]


def open_for_swimmer(db: DBSession, swimmer: models.Swimmer) -> list:
    """What the swimmer has to do: from land coaches agreed right now, less any their coach paused."""
    ids = [coach.id for _, coach in active_for(db, swimmer)]
    return [(s, c) for s, c in sets_for(db, swimmer.id, ids) if s.status == "open" and not s.paused] if ids else []


def finish(db: DBSession, swimmer: models.Swimmer, set_id: int, session: Optional[models.SwimmerLandSession]) -> None:
    """Done, with what they logged for it, or skipped."""
    row = next((s for s, _ in open_for_swimmer(db, swimmer) if s.id == set_id), None)
    if not row and session:
        return                      # taken off while they were filling it in: their log still counts
    if not row:
        raise HTTPException(404, "That set session isn't there any more. Your land coach may have taken it off.")
    row.status, row.done_at = "done" if session else "skipped", N.now()
    row.done_session_id = session.id if session else None


def undo_for(db: DBSession, session_id: int) -> None:
    """The log for it was deleted, so it's waiting to be done again."""
    for row in db.query(models.LandSetSession).filter(models.LandSetSession.done_session_id == session_id).all():
        row.status, row.done_at, row.done_session_id = "open", None, None
