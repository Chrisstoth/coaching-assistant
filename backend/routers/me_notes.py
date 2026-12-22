"""The swimmer side's notes, trackers, sharing switches and first-run guide.

Mounted under /me with the rest of the swimmer side (routers/me.py), and behind
the same sign-in, rules page and read-only coach preview."""
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.database import get_db
from backend.routers.me import Me, current, ready, writer
from backend.services import swimmer_notes as N
from backend.services import swimmer_side as side

router = APIRouter()


# ---------------------------------------------------------------- settings, guide, sharing

def guide_seen(db: DBSession, me: Me) -> bool:
    if me.preview:
        return True
    return db.query(models.SwimmerGuideSeen).filter_by(access_id=me.access.id, guide=N.GUIDE).first() is not None


@router.get("/settings")
def settings(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    return {
        "first_name": (me.swimmer.name or "").split(" ")[0],
        "guide": N.GUIDE,
        "guide_seen": guide_seen(db, me),
        "sharing": N.sharing_state(db, me.swimmer),
        "preview": me.preview,
    }


@router.post("/guide/seen")
def mark_guide_seen(me: Me = Depends(current), db: DBSession = Depends(get_db)):
    if me.preview:
        return {"ok": True}         # the coach looking doesn't put it away for the swimmer
    if not guide_seen(db, me):
        db.add(models.SwimmerGuideSeen(access_id=me.access.id, guide=N.GUIDE))
        db.commit()
    return {"ok": True}


class Switch(BaseModel):
    on: bool


@router.post("/sharing/{kind}")
def switch_sharing(kind: str, body: Switch, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    return {"sharing": N.set_sharing(db, me.swimmer, kind, "swimmer", body.on)}


# ---------------------------------------------------------------- notes

class Value(BaseModel):
    tracker_id: int
    value: Any


class NewNote(BaseModel):
    kind: str
    ref: dict
    text: Optional[str] = None
    private: bool = False
    values: List[Value] = []
    ratings: Optional[dict] = None   # out of 5, to one decimal: see swimmer_notes.RATINGS
    review: bool = False             # a review (ratings and words) replaces their last one on the same thing


def _mine(db: DBSession, me: Me):
    q = db.query(models.SwimmerNote).filter(models.SwimmerNote.swimmer_id == me.swimmer.id,
                                            models.SwimmerNote.deleted_at.is_(None))
    if me.preview:      # the coach previewing sees only what was shared with them
        q = q.filter(models.SwimmerNote.held.is_(False), models.SwimmerNote.shared_at.isnot(None))
    return q


@router.get("/notes")
def notes(kind: Optional[str] = None, key: Optional[str] = None, session: Optional[int] = None,
          match: Optional[str] = None, limit: int = 200, me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    """The swimmer's notes, newest first: all of them, one kind, one thing (key), or
    one session and its lines. With key, `alike` holds notes on the same set or event
    elsewhere."""
    q = _mine(db, me)
    if kind:
        q = q.filter(models.SwimmerNote.subject_kind == kind)
    if key:
        q = q.filter(models.SwimmerNote.subject_key == key)
    if session is not None:
        q = q.filter((models.SwimmerNote.subject_key == f"session:{session}")
                     | models.SwimmerNote.subject_key.like(f"line:{session}:%"))
    rows = q.order_by(models.SwimmerNote.created_at.desc(), models.SwimmerNote.id.desc()).limit(max(1, min(limit, 500))).all()
    out = {"notes": N.notes_out(db, rows)}
    if match:
        alike = _mine(db, me).filter(models.SwimmerNote.match_key == match)
        if key:
            alike = alike.filter(models.SwimmerNote.subject_key != key)
        out["alike"] = N.notes_out(db, alike.order_by(models.SwimmerNote.subject_date.desc(),
                                                      models.SwimmerNote.id.desc()).limit(20).all())
    return out


@router.post("/notes/subject")
def describe(body: NewNote, me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    """What a note on this would be on, and the key and match to look its notes up by."""
    s = N.subject(db, me.swimmer, body.kind, body.ref)
    return {"key": s["key"], "label": s["label"], "context": s["context"], "match": s["match"]}


@router.post("/notes")
def add_note(body: NewNote, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    s = N.subject(db, me.swimmer, body.kind, body.ref)
    text = N.tidy_note(body.text)
    trackers = {}
    parsed = []
    for v in body.values:
        t = db.get(models.SwimmerTracker, v.tracker_id)
        if not t or t.swimmer_id != me.swimmer.id or t.archived:
            raise HTTPException(404, "Tracker not found")
        if t.id in trackers:
            continue
        trackers[t.id] = t
        parsed.append((t, *N.parse_value(t, v.value)))
    ratings = N.parse_ratings(body.kind, body.ratings)
    if not text and not parsed and not ratings:
        raise HTTPException(422, "Write a note, rate it or log a value first.")

    notes_on = N.sharing_active(db, me.swimmer, "notes") and not body.private
    trackers_on = N.sharing_active(db, me.swimmer, "trackers") and not body.private
    going = " · ".join(x for x in [text if notes_on else None] + [
        words for t, _, words in parsed if words and trackers_on and not t.private] if x)
    # Only words that would reach the coach are checked: a private note is the swimmer's alone.
    held = bool(going) and bool(side.hold_if_needed(db, going, "note", me.swimmer.id, me.access.id))
    stamp = N.now()
    shared = stamp if notes_on and (text or ratings) and not held else None
    note = None
    if body.review:
        earlier = _mine(db, me).filter(models.SwimmerNote.subject_key == s["key"]).order_by(models.SwimmerNote.id.desc()).all()
        note = next((n for n in earlier if n.ratings), None)
    if note:
        note.text, note.ratings, note.private, note.held = text, ratings, body.private, held
        note.subject_label, note.subject_context = s["label"], s["context"]
        note.shared_at = shared
    else:
        note = models.SwimmerNote(
            swimmer_id=me.swimmer.id, access_id=me.access.id, subject_kind=body.kind, subject_key=s["key"],
            subject_label=s["label"], subject_context=s["context"], subject_date=s["date"], match_key=s["match"],
            text=text, ratings=ratings, private=body.private, held=held, shared_at=shared)
        db.add(note)
    db.flush()
    for t, number, words in parsed:
        db.add(models.SwimmerTrackerValue(
            tracker_id=t.id, note_id=note.id, swimmer_id=me.swimmer.id, value_num=number, value_text=words,
            shared_at=stamp if trackers_on and not t.private and not held else None))
    db.commit()
    return {"note": N.notes_out(db, [note])[0],
            "held_because": side.message_check(going) if held else []}


@router.delete("/notes/{note_id}")
def delete_note(note_id: int, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    n = db.get(models.SwimmerNote, note_id)
    if not n or n.swimmer_id != me.swimmer.id or n.deleted_at:
        raise HTTPException(404, "Note not found")
    n.deleted_at = N.now()
    db.commit()
    return {"ok": True, "was_shared": bool(n.shared_at)}


# ---------------------------------------------------------------- trackers

class NewTracker(BaseModel):
    name: str
    kind: str
    unit: Optional[str] = None


class TrackerChange(BaseModel):
    private: Optional[bool] = None
    archived: Optional[bool] = None


@router.get("/trackers")
def trackers(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    rows = db.query(models.SwimmerTracker).filter(models.SwimmerTracker.swimmer_id == me.swimmer.id).order_by(
        models.SwimmerTracker.archived, models.SwimmerTracker.id).all()
    have = {N.norm(t.name) for t in rows}
    if me.preview:      # the coach previewing sees only tracker values shared with them
        out = [{**N.tracker_out(db, t, for_coach=True), "private": False, "archived": t.archived} for t in rows]
        out = [t for t in out if t["values"]]
    else:
        out = [N.tracker_out(db, t) for t in rows]
    return {"trackers": out, "presets": [p for p in N.PRESETS if N.norm(p["name"]) not in have]}


@router.post("/trackers")
def add_tracker(body: NewTracker, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    name = N.tidy(body.name, 60, "the name")
    if not name:
        raise HTTPException(422, "Give it a name.")
    if body.kind not in N.TRACKER_KINDS:
        raise HTTPException(422, "Pick what kind of thing it is.")
    unit = N.tidy(body.unit, 20, "the unit") if body.kind == "number" else None
    if side.hold_if_needed(db, " ".join(x for x in (name, unit) if x), "tracker", me.swimmer.id, me.access.id):
        db.commit()
        raise HTTPException(422, "That reads like a message, so it can't be a tracker's name.")
    mine = db.query(models.SwimmerTracker).filter(models.SwimmerTracker.swimmer_id == me.swimmer.id).all()
    if any(N.norm(t.name) == N.norm(name) and not t.archived for t in mine):
        raise HTTPException(409, "You already track that.")
    if len([t for t in mine if not t.archived]) >= 30:
        raise HTTPException(422, "That's 30 trackers: put one away first.")
    t = models.SwimmerTracker(swimmer_id=me.swimmer.id, name=name, kind=body.kind, unit=unit)
    db.add(t)
    db.commit()
    return {"tracker": N.tracker_out(db, t)}


@router.patch("/trackers/{tracker_id}")
def change_tracker(tracker_id: int, body: TrackerChange, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    t = db.get(models.SwimmerTracker, tracker_id)
    if not t or t.swimmer_id != me.swimmer.id:
        raise HTTPException(404, "Tracker not found")
    if body.private is not None:
        t.private = body.private
    if body.archived is not None:
        t.archived = body.archived
    db.commit()
    return {"tracker": N.tracker_out(db, t)}
