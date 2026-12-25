"""Swimmer notes, trackers and sharing agreements (docs/design/swimmer-view.md).

A note can sit on anything in the swimmer's view: a line of a session sheet, a
session, a race, a meet, a week of the plan or a day. It's the swimmer's own. It
reaches the coach only if the notes agreement was on when it was written, the
swimmer didn't mark it "just for me", and it passed the message check. Turning
sharing off stops new notes going; ones already shared stay with the coach.

Trackers are whatever the swimmer wants to follow. A value is always logged with
a note, so it carries what it was on and when.
"""
import hashlib
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import swimmer_side as side
from backend.services.goals import fmt_time
from backend.services.qualification_service import parse_time_seconds

GUIDE = "notes-1"
NOTE_LIMIT = 500
SUBJECT_KINDS = ("line", "session", "swim", "meet", "week", "day")
SHARING_KINDS = {"notes": "Your notes", "trackers": "Your trackers", "land": "Your land training",
                 "land_ai": "Your land training, for your coach's AI staff"}
# An agreement that only holds while another one does
NEEDS = {"land_ai": "land"}
TRACKER_KINDS = ("time", "number", "scale", "yesno", "words")
# What a swimmer can rate, out of 5 to one decimal, on a session, a meet or a race.
RATINGS = {
    "session": ("attitude", "execution", "energy_before", "energy_after", "discipline"),
    "meet": ("overall",),
    "swim": ("plan", "feel", "energy_before", "energy_after", "attitude", "nerves"),
}
PRESETS = [
    {"name": "Times held", "kind": "time", "unit": None, "hint": "The time you held on a set, e.g. 1:12"},
    {"name": "Effort", "kind": "scale", "unit": None, "hint": "How hard it felt, 1 to 10"},
    {"name": "Strokes per length", "kind": "number", "unit": "strokes", "hint": "Count one length"},
]


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value) -> Optional[str]:
    return value.isoformat() if value else None


def norm(text: Optional[str]) -> str:
    return " ".join(str(text or "").split()).lower()


def tidy(text: Optional[str], limit: int, what: str = "it") -> Optional[str]:
    text = " ".join(str(text or "").split())
    if len(text) > limit:
        raise HTTPException(422, f"Keep {what} to {limit} characters.")
    return text or None


def tidy_note(text: Optional[str]) -> Optional[str]:
    """Notes keep their line breaks."""
    text = "\n".join(" ".join(line.split()) for line in str(text or "").strip().splitlines()).strip()
    if len(text) > NOTE_LIMIT:
        raise HTTPException(422, f"Keep a note to {NOTE_LIMIT} characters.")
    return text or None


def day_text(d: Optional[date]) -> str:
    return f"{d:%a} {d.day} {d:%b}" if d else ""


# ---------------------------------------------------------------- sharing

def needs_parent(swimmer: models.Swimmer) -> bool:
    age = side.age_on(swimmer.dob, date.today())
    return age is None or age < 18


def sharing_row(db: DBSession, swimmer_id: int, kind: str) -> Optional[models.SwimmerSharing]:
    return db.query(models.SwimmerSharing).filter_by(swimmer_id=swimmer_id, kind=kind).first()


def sharing_state(db: DBSession, swimmer: models.Swimmer) -> dict:
    parent = needs_parent(swimmer)
    out = {}
    for kind, label in SHARING_KINDS.items():
        row = sharing_row(db, swimmer.id, kind)
        s, p, c = (row.swimmer_at, row.parent_at, row.coach_at) if row else (None, None, None)
        out[kind] = {
            "label": label, "swimmer_at": iso(s), "parent_at": iso(p), "coach_at": iso(c),
            "needs_parent": parent, "active": bool(s and c and (p or not parent)),
        }
    for kind, first in NEEDS.items():
        out[kind]["needs"] = first
        out[kind]["active"] = out[kind]["active"] and out[first]["active"]
    return out


def sharing_active(db: DBSession, swimmer: models.Swimmer, kind: str) -> bool:
    return sharing_state(db, swimmer)[kind]["active"]


def set_sharing(db: DBSession, swimmer: models.Swimmer, kind: str, who: str, on: bool) -> dict:
    """Someone agrees, or stops it. Stopping clears every agreement, so starting
    again needs everyone again. The coach can only accept what the swimmer started."""
    if kind not in SHARING_KINDS:
        raise HTTPException(404, "Nothing to share by that name")
    row = sharing_row(db, swimmer.id, kind)
    if on and kind in NEEDS:
        first = sharing_row(db, swimmer.id, NEEDS[kind])
        if not first or not getattr(first, f"{who}_at"):
            raise HTTPException(409, "Turn on sharing with the coach first: this one builds on it." if who == "swimmer"
                                else "Accept the sharing with you first: this one builds on it.")
    if on:
        if who == "coach" and not (row and row.swimmer_at):
            raise HTTPException(409, "The swimmer hasn't turned this on, so there's nothing to accept yet.")
        if row is None:
            row = models.SwimmerSharing(swimmer_id=swimmer.id, kind=kind)
            db.add(row)
        setattr(row, f"{who}_at", now())
    elif row:
        row.swimmer_at = row.parent_at = row.coach_at = None
    if not on:
        for other, first in NEEDS.items():          # what built on it stops with it
            built = sharing_row(db, swimmer.id, other) if first == kind else None
            if built and (built.swimmer_at or built.parent_at or built.coach_at):
                built.swimmer_at = built.parent_at = built.coach_at = None
                db.add(models.SwimmerSharingEvent(swimmer_id=swimmer.id, kind=other, who=who, action="off"))
        if kind in ("land", "land_ai"):             # the staff's copy goes straight away
            db.query(models.LandTrainingShared).filter(
                models.LandTrainingShared.swimmer_id == swimmer.id).delete(synchronize_session=False)
    db.add(models.SwimmerSharingEvent(swimmer_id=swimmer.id, kind=kind, who=who, action="on" if on else "off"))
    if kind in ("land", "land_ai"):                 # goals and set sessions come and go with it
        from backend.services import swimmer_land
        db.flush()
        swimmer_land.sync_plan(db, swimmer)
    db.commit()
    return sharing_state(db, swimmer)


# ---------------------------------------------------------------- what a note is on

def subject(db: DBSession, swimmer: models.Swimmer, kind: str, ref: dict) -> dict:
    """Checks the swimmer can see the thing, and describes it as they saw it."""
    ref = ref or {}
    today = date.today()

    def visible_session():
        s = db.get(models.Session, int(ref.get("session_id") or 0))
        if not s or not side.session_visible(s, swimmer, today):
            raise HTTPException(404, "Session not found")
        return s

    def session_words(s):
        return " · ".join(x for x in (day_text(s.date), s.start_time, s.title) if x)

    if kind == "session":
        s = visible_session()
        return {"key": f"session:{s.id}", "label": s.title or "Session", "context": session_words(s), "date": s.date, "match": None}
    if kind == "line":
        s = visible_session()
        text = tidy(ref.get("text"), 200, "the line")
        if not text:
            raise HTTPException(422, "Pick a line first.")
        digest = hashlib.sha1(norm(text).encode("utf-8")).hexdigest()[:12]
        return {"key": f"line:{s.id}:{digest}", "label": text, "context": session_words(s), "date": s.date,
                "match": f"line:{norm(text)}"[:250]}
    if kind == "swim":
        t = db.get(models.SwimTime, int(ref.get("swim_id") or 0))
        if not t or t.swimmer_id != swimmer.id:
            raise HTTPException(404, "Swim not found")
        # The event as the coach's side reads it, so '50 100 Freestyle L' and
        # '100 Freestyle LCM' are the same race
        from backend.services.target_times import course_of, race_event
        distance, stroke = race_event(t)
        event = " ".join(x for x in ((f"{distance} {stroke}" if distance and stroke else t.event), course_of(t)) if x)
        label = " · ".join(x for x in (event, fmt_time(t.time_seconds)) if x)
        context = " · ".join(x for x in (t.meet, day_text(t.date), t.round) if x)
        return {"key": f"swim:{t.id}", "label": label, "context": context or None, "date": t.date,
                "match": f"event:{norm(event)}" if event else None}
    if kind == "meet":
        m = db.get(models.Meet, int(ref.get("meet_id") or 0))
        if not m:
            raise HTTPException(404, "Meet not found")
        return {"key": f"meet:{m.id}", "label": m.name, "context": day_text(m.date) or None, "date": m.date, "match": None}
    if kind in ("week", "day"):
        try:
            d = date.fromisoformat(str(ref.get("date") or ""))
        except ValueError:
            raise HTTPException(422, "Which date?")
        label = f"Week of {d.day} {d:%b}" if kind == "week" else day_text(d)
        return {"key": f"{kind}:{d.isoformat()}", "label": label, "context": None, "date": d, "match": None}
    raise HTTPException(422, "Notes go on a line, session, race, meet, week or day.")


# ---------------------------------------------------------------- tracker values

def parse_ratings(kind: str, ratings) -> Optional[dict]:
    """Only the ratings that were set, each 1 to 5 to one decimal; None when none were."""
    if not ratings:
        return None
    if not isinstance(ratings, dict):
        raise HTTPException(422, "Ratings go as a list of what and how much.")
    allowed = RATINGS.get(kind, ())
    out = {}
    for key, value in ratings.items():
        if value is None:
            continue
        if key not in allowed:
            raise HTTPException(422, f"Can't rate {key} on this.")
        try:
            number = round(float(value), 1)
        except (TypeError, ValueError):
            raise HTTPException(422, "Ratings are numbers from 1 to 5.")
        if not 1 <= number <= 5:
            raise HTTPException(422, "Ratings are from 1 to 5.")
        out[key] = number
    return out or None


def parse_value(tracker: models.SwimmerTracker, value) -> tuple:
    """(number, words) for a tracker's kind, or a 422 saying what's wanted."""
    if tracker.kind == "words":
        words = tidy(value, 120, "it")
        if not words:
            raise HTTPException(422, f"Write something for {tracker.name}.")
        return None, words
    if tracker.kind == "yesno":
        if value in (True, "yes", "Yes", 1, "1"):
            return 1.0, None
        if value in (False, "no", "No", 0, "0"):
            return 0.0, None
        raise HTTPException(422, f"Yes or no for {tracker.name}.")
    if tracker.kind == "time":
        seconds = parse_time_seconds(value)
        if seconds is None or seconds <= 0 or seconds > 3600:
            raise HTTPException(422, f"Write {tracker.name} as a time, like 1:12.5 or 34.2.")
        return round(seconds, 2), None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        raise HTTPException(422, f"{tracker.name} needs a number.")
    if tracker.kind == "scale" and not (1 <= number <= 10):
        raise HTTPException(422, f"{tracker.name} is 1 to 10.")
    return number, None


def value_text(tracker: models.SwimmerTracker, v: models.SwimmerTrackerValue) -> str:
    if tracker.kind == "words":
        return v.value_text or ""
    if tracker.kind == "yesno":
        return "yes" if v.value_num else "no"
    if tracker.kind == "time":
        return fmt_time(v.value_num)
    n = v.value_num
    shown = str(int(n)) if n is not None and float(n).is_integer() else f"{n:g}"
    return f"{shown}/10" if tracker.kind == "scale" else f"{shown}{' ' + tracker.unit if tracker.unit else ''}"


# ---------------------------------------------------------------- reading back

def note_out(n: models.SwimmerNote, values: list, trackers: dict, for_coach: bool = False) -> dict:
    out = {
        "id": n.id, "kind": n.subject_kind, "key": n.subject_key, "label": n.subject_label,
        "context": n.subject_context, "date": n.subject_date.isoformat() if n.subject_date else None,
        "text": n.text, "ratings": n.ratings or {}, "created_at": iso(n.created_at),
        "values": [
            {"tracker_id": v.tracker_id, "tracker": trackers[v.tracker_id].name, "value": value_text(trackers[v.tracker_id], v)}
            for v in values if v.tracker_id in trackers and (not for_coach or v.shared_at)
        ],
    }
    if for_coach:
        if not n.shared_at:
            out["text"] = None          # a value shared through the trackers agreement, without the words
            out["ratings"] = {}
        return out
    out.update({"private": n.private, "held": n.held, "shared": bool(n.shared_at)})
    return out


def notes_out(db: DBSession, notes: list, for_coach: bool = False) -> list:
    if not notes:
        return []
    ids = [n.id for n in notes]
    values = db.query(models.SwimmerTrackerValue).filter(models.SwimmerTrackerValue.note_id.in_(ids)).all()
    trackers = {t.id: t for t in db.query(models.SwimmerTracker).filter(
        models.SwimmerTracker.id.in_({v.tracker_id for v in values} or {0})).all()}
    by_note = {}
    for v in values:
        by_note.setdefault(v.note_id, []).append(v)
    return [note_out(n, by_note.get(n.id, []), trackers, for_coach) for n in notes]


def tracker_out(db: DBSession, t: models.SwimmerTracker, for_coach: bool = False) -> dict:
    q = db.query(models.SwimmerTrackerValue, models.SwimmerNote).join(
        models.SwimmerNote, models.SwimmerNote.id == models.SwimmerTrackerValue.note_id).filter(
        models.SwimmerTrackerValue.tracker_id == t.id)
    if for_coach:
        q = q.filter(models.SwimmerTrackerValue.shared_at.isnot(None))
    else:
        q = q.filter(models.SwimmerNote.deleted_at.is_(None))
    rows = q.order_by(models.SwimmerNote.subject_date, models.SwimmerTrackerValue.id).all()
    return {
        "id": t.id, "name": t.name, "kind": t.kind, "unit": t.unit,
        **({} if for_coach else {"private": t.private, "archived": t.archived}),
        "values": [
            {"id": v.id, "number": v.value_num, "value": value_text(t, v), "label": n.subject_label,
             "context": n.subject_context, "date": n.subject_date.isoformat() if n.subject_date else None,
             "note_id": n.id}
            for v, n in rows
        ],
    }


def shared_with_coach(db: DBSession, swimmer_id: int, limit: int = 30) -> dict:
    """What the coach may read: notes and tracker values that were shared when they
    were written. Deleting a note later doesn't take back what the coach already had."""
    notes = db.query(models.SwimmerNote).filter(
        models.SwimmerNote.swimmer_id == swimmer_id, models.SwimmerNote.held.is_(False)).filter(
        (models.SwimmerNote.shared_at.isnot(None)) | models.SwimmerNote.id.in_(
            db.query(models.SwimmerTrackerValue.note_id).filter(
                models.SwimmerTrackerValue.swimmer_id == swimmer_id,
                models.SwimmerTrackerValue.shared_at.isnot(None)))).order_by(
        models.SwimmerNote.created_at.desc(), models.SwimmerNote.id.desc()).limit(limit).all()
    tracker_ids = {v for (v,) in db.query(models.SwimmerTrackerValue.tracker_id).filter(
        models.SwimmerTrackerValue.swimmer_id == swimmer_id, models.SwimmerTrackerValue.shared_at.isnot(None)).distinct()}
    trackers = db.query(models.SwimmerTracker).filter(models.SwimmerTracker.id.in_(tracker_ids or {0})).order_by(
        models.SwimmerTracker.id).all()
    return {"notes": notes_out(db, notes, for_coach=True), "trackers": [tracker_out(db, t, for_coach=True) for t in trackers]}
