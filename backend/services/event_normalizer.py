"""Canonical competition-event storage and matching helpers."""
import re
from datetime import date
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models


STROKE_ALIASES = {
    "free": "freestyle", "freestyle": "freestyle", "fc": "freestyle",
    "back": "backstroke", "backstroke": "backstroke", "bk": "backstroke",
    "breast": "breaststroke", "breaststroke": "breaststroke", "br": "breaststroke",
    "fly": "butterfly", "butterfly": "butterfly", "bf": "butterfly",
    "im": "individual medley", "individual medley": "individual medley",
    "medley": "medley",
}


def canonicalize_event(value: str) -> str:
    text = (value or "").lower().replace("×", "x")
    text = re.sub(r"\bevent\s*\d+[a-z]?\b", " ", text)
    text = re.sub(r"\b(scm|lcm|short course|long course|heats?|finals?|semi[- ]?finals?)\b", " ", text)
    text = re.sub(r"\b(male|female|boys?|girls?|men|women|mixed)\b", " ", text)
    text = re.sub(r"\b(25|50|100|200|400|800|1500)\s*m\b", r"\1", text)
    # "I.M.", "I/M" and "I M" are timetable spellings of IM; stripping the
    # dots would leave "i m", which no stroke matches.
    text = re.sub(r"\bi\s*[./]?\s*m\b", "im", text)
    text = re.sub(r"[^a-z0-9x ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    distance_match = re.search(r"\b(25|50|100|200|400|800|1500)\b", text)
    relay_match = re.search(r"\b(4\s*x\s*(?:25|50|100|200))\b", text)
    distance = relay_match.group(1).replace(" ", "") if relay_match else (distance_match.group(1) if distance_match else "")

    stroke = ""
    for alias in sorted(STROKE_ALIASES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", text):
            stroke = STROKE_ALIASES[alias]
            break
    relay = " relay" if "relay" in text or relay_match else ""
    canonical = " ".join(part for part in (distance, stroke) if part).strip()
    return (canonical + relay).strip() or text


def event_parts(value: str) -> tuple[Optional[int], Optional[str]]:
    canonical = canonicalize_event(value)
    distance_match = re.match(r"^(\d+)", canonical)
    distance = int(distance_match.group(1)) if distance_match else None
    stroke = next((stroke for stroke in set(STROKE_ALIASES.values()) if stroke in canonical), None)
    return distance, stroke


def sync_meet_session_events(session: models.MeetSession, db: DBSession) -> list[models.MeetEvent]:
    existing = db.query(models.MeetEvent).filter(models.MeetEvent.meet_session_id == session.id).all()
    existing_ids = [event.id for event in existing]
    if existing_ids:
        db.query(models.MeetEntry).filter(models.MeetEntry.meet_event_id.in_(existing_ids)).update(
            {"meet_event_id": None}, synchronize_session=False,
        )
        for event in existing:
            db.delete(event)
        db.flush()

    created = []
    for index, raw in enumerate(session.events or []):
        item = raw if isinstance(raw, dict) else {"name": str(raw)}
        name = item.get("name") or str(raw)
        distance, stroke = event_parts(name)
        event = models.MeetEvent(
            meet_id=session.meet_id,
            meet_session_id=session.id,
            event_number=str(item.get("number")) if item.get("number") is not None else None,
            name=name,
            canonical_event=canonicalize_event(name),
            distance=distance,
            stroke=stroke,
            gender=item.get("gender"),
            round=item.get("round"),
            scheduled_time=item.get("start_time"),
            order_index=index,
            raw_data=item,
        )
        db.add(event)
        created.append(event)
    db.flush()
    relink_meet_entries(session.meet_id, db)
    return created


_FEMALE_WORDS = re.compile(r"\b(female|females|girls?|women|woman|ladies|womens)\b")
_MALE_WORDS = re.compile(r"\b(male|males|boys?|men|man|mens)\b")
_OPEN_WORDS = re.compile(r"\b(open|mixed)\b")


def gender_of(value: Optional[str]) -> Optional[str]:
    """'F', 'M', 'O' (open or mixed: anyone may swim it) or None, read from a
    gender field ("F", "Girls", "Open/Male") or an event name ("Female 50 Free").
    "Open/Male" is the boys' event: girls have their own."""
    text = (value or "").strip().lower()
    if not text:
        return None
    if text in ("f", "g", "w"):
        return "F"
    if text in ("m", "b"):
        return "M"
    if text in ("o", "x"):
        return "O"
    female = bool(_FEMALE_WORDS.search(text))
    male = bool(_MALE_WORDS.search(text))
    if female and male:
        return "O"
    if female:
        return "F"
    if male:
        return "M"
    if _OPEN_WORDS.search(text):
        return "O"
    # Programme shorthand at the start of an event: "F 14+ 50m Backstroke",
    # "O/M 10-13 200m IM" (open/male: the boys' event), "G 12 100 Free".
    # A lone "M" is left alone: some programmes mean male, others mixed.
    lead = _GENDER_SHORTHAND.match(text)
    if lead:
        return "M" if lead.group(1) in ("o/m", "b") else "F"
    return None


_GENDER_SHORTHAND = re.compile(r"^\s*(o/m|f|g|w|b)(?=[\s\d])")

# Age bands in an event name: "10-13", "10 -13", "14+", "15 & over",
# "11 & under", or a single age before the distance ("O/M 14 50m Breaststroke").
_AGE_RANGE = re.compile(r"(?<![\dx.])(\d{1,2})\s*-\s*(\d{1,2})(?!\s*m\b)(?!\d)")
_AGE_OVER = re.compile(r"(?<![\dx.])(\d{1,2})\s*(?:\+|(?:yrs?|years?)?\s*(?:&|and)\s*(?:over|o)\b|\s*(?:yrs?|years?)?\s*/?\s*o(?:ver)?\b)",
                       re.IGNORECASE)
_AGE_UNDER = re.compile(r"(?<![\dx.])(\d{1,2})\s*(?:yrs?|years?)?\s*(?:&|and)?\s*(?:under|u)\b", re.IGNORECASE)
_AGE_SINGLE = re.compile(r"(?<![\dx.])(\d{1,2})\s*(?:yrs?|years?)?\s+(?=\d{2,4}\s*m\b)", re.IGNORECASE)


def age_band(name: Optional[str]) -> Optional[tuple]:
    """(youngest, oldest) the event is for, from its name; None when it names no ages."""
    text = name or ""
    for pattern, shape in ((_AGE_RANGE, lambda m: (int(m.group(1)), int(m.group(2)))),
                           (_AGE_OVER, lambda m: (int(m.group(1)), 99)),
                           (_AGE_UNDER, lambda m: (0, int(m.group(1)))),
                           (_AGE_SINGLE, lambda m: (int(m.group(1)), int(m.group(1))))):
        found = pattern.search(text)
        if found:
            low, high = shape(found)
            if 5 <= low <= 25 or (low == 0 and 5 <= high <= 25):
                return low, high
    return None


def age_at_meet(swimmer: Optional["models.Swimmer"], meet: Optional["models.Meet"]) -> Optional[tuple]:
    """The ages a gala may count a swimmer as: first on 31 December of its
    year (most UK age-group galas), then on its first day. None when either
    date is missing."""
    if not swimmer or not getattr(swimmer, "dob", None) or not meet or not meet.date:
        return None
    dob, day = swimmer.dob, meet.date
    on_day = day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))
    return (day.year - dob.year, on_day)


def event_gender(event: "models.MeetEvent") -> Optional[str]:
    """A timetable event's gender, from its gender field or else its name."""
    return gender_of(event.gender) or gender_of(event.name)


def find_meet_event(
    meet_id: int, event_name: str, db: DBSession, gender: Optional[str] = None,
    age=None,
) -> Optional[models.MeetEvent]:
    """Find the timetable event for an entry. When girls and boys swim the same
    event in different sessions, take the one for the swimmer's gender, then an
    open one; never the other gender's - better no day than the wrong day.
    Likewise for age groups: a 12-year-old's 100 Fly is the 10-13 race, not
    the 14+ one a month earlier."""
    canonical = canonicalize_event(event_name)
    candidates = db.query(models.MeetEvent).filter(
        models.MeetEvent.meet_id == meet_id,
        models.MeetEvent.canonical_event == canonical,
    ).all()
    # age: one age, or the ages to try in turn (see age_at_meet).
    ages = [age] if isinstance(age, int) else [a for a in (age or []) if a is not None]
    for each in ages:
        fitting = [event for event in candidates
                   if (band := age_band(event.name)) is None or band[0] <= each <= band[1]]
        if fitting:
            candidates = fitting
            break
    else:
        if ages:
            candidates = [event for event in candidates if age_band(event.name) is None]
    if not candidates:
        return None

    def when(event):
        session = event.meet_session
        return (
            (session.date if session and session.date else date.max),
            (session.order_index or 0) if session else 0,
            event.order_index or 0,
        )

    candidates.sort(key=when)
    wanted = gender_of(gender) or gender_of(event_name)
    if wanted not in ("F", "M"):
        return candidates[0]
    for preferred in (wanted, "O", None):
        for event in candidates:
            if event_gender(event) == preferred:
                return event
    return None


def relink_meet_entries(meet_id: int, db: DBSession) -> int:
    """Link each of a gala's entries to its timetable event; returns how many changed."""
    changed = 0
    entries = db.query(models.MeetEntry).filter(models.MeetEntry.meet_id == meet_id).all()
    meet = db.get(models.Meet, meet_id)
    for entry in entries:
        matched = find_meet_event(meet_id, entry.event_name, db, entry.swimmer.gender if entry.swimmer else None,
                                  age_at_meet(entry.swimmer, meet))
        canonical = canonicalize_event(entry.event_name)
        new_id = matched.id if matched else None
        if entry.canonical_event != canonical or entry.meet_event_id != new_id:
            changed += 1
        entry.canonical_event = canonical
        entry.meet_event_id = new_id
    return changed


def upsert_meet_entry(
    meet_id: int,
    swimmer_id: int,
    event_name: str,
    db: DBSession,
    *,
    priority: Optional[str] = None,
    target_time: Optional[str] = None,
    entry_time: Optional[str] = None,
    source: str = "manual",
) -> models.MeetEntry:
    canonical = canonicalize_event(event_name)
    entry = db.query(models.MeetEntry).filter(
        models.MeetEntry.meet_id == meet_id,
        models.MeetEntry.swimmer_id == swimmer_id,
        models.MeetEntry.canonical_event == canonical,
    ).first()
    swimmer = db.get(models.Swimmer, swimmer_id)
    event = find_meet_event(meet_id, event_name, db, swimmer.gender if swimmer else None,
                            age_at_meet(swimmer, db.get(models.Meet, meet_id)))
    if not entry:
        entry = models.MeetEntry(
            meet_id=meet_id,
            swimmer_id=swimmer_id,
            event_name=event_name,
            canonical_event=canonical,
        )
        db.add(entry)
    entry.meet_event_id = event.id if event else None
    entry.priority = priority or entry.priority
    entry.target_time = target_time or entry.target_time
    entry.entry_time = entry_time or entry.entry_time
    entry.source = source
    entry.status = "confirmed"
    return entry


def recanonicalise_events(db: DBSession) -> int:
    """Bring stored timetable events, entries and standards in line with
    canonicalize_event after it learns a new spelling, and relink the entries
    of any gala whose timetable or entries changed. Returns rows changed."""
    changed = 0
    meets = set()
    for event in db.query(models.MeetEvent).all():
        canonical = canonicalize_event(event.name)
        if canonical != event.canonical_event:
            event.canonical_event = canonical
            event.distance, event.stroke = event_parts(event.name)
            meets.add(event.meet_id)
            changed += 1
    for entry in db.query(models.MeetEntry).all():
        if canonicalize_event(entry.event_name) != entry.canonical_event:
            meets.add(entry.meet_id)
            changed += 1
    for standard in db.query(models.QualificationStandard).all():
        canonical = canonicalize_event(standard.event_name)
        if canonical != standard.canonical_event:
            standard.canonical_event = canonical
            standard.distance, standard.stroke = event_parts(standard.event_name)
            changed += 1
    db.flush()
    for meet_id in meets:
        relink_meet_entries(meet_id, db)
    return changed


def recanonicalise_events_on_startup() -> None:
    """Never stops the app starting."""
    from backend.database import SessionLocal
    try:
        with SessionLocal() as db:
            changed = recanonicalise_events(db)
            changed += relink_all_meet_entries(db)
            if changed:
                db.commit()
    except Exception:  # noqa: BLE001
        pass


def relink_all_meet_entries(db: DBSession) -> int:
    """Relink every gala's entries, so a better matching rule (such as reading
    "Open/Male" as the boys' event) corrects links made before it."""
    meet_ids = {row[0] for row in db.query(models.MeetEntry.meet_id).distinct().all()}
    changed = sum(relink_meet_entries(meet_id, db) for meet_id in meet_ids)
    db.flush()
    return changed
