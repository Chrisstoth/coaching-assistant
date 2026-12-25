"""The swimmer's own land training log (docs/design/swimmer-view.md, Land training).

Gym, circuits, mobility, a run: what they did, how it felt, and how it's moving
over time. It is theirs, and there is no AI here. With the "land" agreement on, a
copy of each session is kept for the coach as it was when saved. With "land_ai" on
too, the bare facts are copied to land_training_shared, the only land training the
coach's staff may ever read.
"""
import math
from collections import Counter
from datetime import date, timedelta
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import swimmer_notes as N
from backend.services import swimmer_side as side
from backend.services.land_words import AREAS, KINDS, PARTS, SET_BY
from backend.services.swimmer_load import _clock

RATINGS = ("energy_before", "energy_after", "effort", "technique", "power")
SIDES = ("left", "right", "both")

# How an exercise is measured: its fields as (key, needed, most, decimals), and
# the field that says which set was best.
MEASURES = {
    "weight": {"label": "Weight and reps", "fields": (("kg", True, 500, 2), ("reps", True, 500, 0)), "best": "kg"},
    "reps": {"label": "Reps", "fields": (("reps", True, 1000, 0),), "best": "reps"},
    "hold": {"label": "Hold, in seconds", "fields": (("seconds", True, 3600, 0),), "best": "seconds"},
    "distance": {"label": "Distance", "fields": (("metres", True, 200000, 0), ("seconds", False, 36000, 0)), "best": "metres"},
    "height": {"label": "Height or jump, in cm", "fields": (("cm", True, 500, 1),), "best": "cm"},
}
FIELD_WORDS = {"kg": "the weight", "reps": "the reps", "seconds": "the seconds", "metres": "the metres", "cm": "the height"}
PRESETS = [
    ("Squat", "weight"), ("Deadlift", "weight"), ("Romanian deadlift", "weight"), ("Lunge", "weight"),
    ("Bench press", "weight"), ("Overhead press", "weight"), ("Lat pulldown", "weight"), ("Bent-over row", "weight"),
    ("Pull-ups", "reps"), ("Press-ups", "reps"), ("Sit-ups", "reps"), ("Band external rotation", "reps"),
    ("Plank", "hold"), ("Side plank", "hold"), ("Streamline hold", "hold"),
    ("Vertical jump", "height"), ("Box jump", "height"), ("Run", "distance"), ("Bike", "distance"),
]

MAX_EXERCISES, MAX_SETS, MAX_SORE, MAX_ROUTINES = 30, 20, 10, 30
WEEKS = 10
OVERVIEW_WEEKS = 8      # as the pool's attendance
LISTED = 60


def _bad(message: str):
    raise HTTPException(422, message)


def _pick(value, allowed, message: str, needed: bool = False) -> Optional[str]:
    if value in (None, ""):
        if needed:
            _bad(message)
        return None
    if value not in allowed:
        _bad(message)
    return value


def _number(value, most: float, places: int, what: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        _bad(f"Put a number for {what}.")
    if isinstance(value, bool) or not math.isfinite(number):
        _bad(f"Put a number for {what}.")
    if not 0 <= number <= most:
        _bad(f"Check {what}: it goes from 0 to {most:g}.")
    number = round(number, places)
    return int(number) if float(number).is_integer() else number


# ---------------------------------------------------------------- what they type

def parse_exercises(rows, planned: bool = False) -> list:
    """Each exercise with at least one filled-in set. A set left blank is dropped, and
    one half filled in is asked about, so nothing they typed goes missing quietly. One a
    land coach is ``planned``: 3 sets of 8 can leave the weight to the swimmer."""
    if not isinstance(rows or [], list) or len(rows or []) > MAX_EXERCISES:
        _bad(f"Keep it to {MAX_EXERCISES} exercises.")
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            _bad("That exercise couldn't be read.")
        name = N.tidy(row.get("name"), 60, "the exercise name")
        measure = MEASURES.get(row.get("measure"))
        if not name:
            _bad("Give each exercise a name.")
        if not measure:
            _bad(f"Pick how {name} is measured.")
        raw_sets = row.get("sets") or []
        if not isinstance(raw_sets, list) or len(raw_sets) > MAX_SETS:
            _bad(f"Keep {name} to {MAX_SETS} sets.")
        sets = []
        for raw in raw_sets:
            raw = raw if isinstance(raw, dict) else {}
            given = {k: raw.get(k) for k, *_ in measure["fields"] if raw.get(k) not in (None, "")}
            if not given:
                continue
            for key, needed, _, _ in measure["fields"]:
                if needed and key not in given and not planned:
                    _bad(f"{name}: a set is missing {FIELD_WORDS[key]}.")
            done = {k: _number(given[k], most, places, f"{FIELD_WORDS[k]} on {name}")
                    for k, _, most, places in measure["fields"] if k in given}
            if done.get("reps") == 0 or done.get(measure["best"]) == 0 and measure["best"] != "kg":
                _bad(f"{name}: a set has a 0 in it. Take it out if you didn't do it.")
            sets.append(done)
        if not sets:
            _bad(f"Fill in a set for {name}, or take it out.")
        out.append({"name": name, "measure": row["measure"], "sets": sets})
    return out


def parse_ratings(ratings) -> Optional[dict]:
    if not ratings:
        return None
    if not isinstance(ratings, dict):
        _bad("Ratings go as a list of what and how much.")
    out = {}
    for key, value in ratings.items():
        if value is None:
            continue
        if key not in RATINGS:
            _bad("That can't be rated on land training.")
        try:
            number = round(float(value), 1)
        except (TypeError, ValueError):
            _bad("Ratings are numbers from 1 to 5.")
        if not 1 <= number <= 5:
            _bad("Ratings are from 1 to 5.")
        out[key] = number
    return out or None


def parse_soreness(rows) -> Optional[list]:
    if not isinstance(rows or [], list) or len(rows or []) > MAX_SORE:
        _bad(f"Keep it to {MAX_SORE} sore places.")
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            _bad("That sore place couldn't be read.")
        area = _pick(row.get("area"), AREAS, "Pick where it's sore.", needed=True)
        where = _pick(row.get("side"), SIDES, "Left, right or both?")
        level = row.get("level")
        if isinstance(level, bool) or level not in (1, 2, 3, 4, 5):
            _bad(f"How sore is the {AREAS[area].lower()}, 1 to 5?")
        if any(s["area"] == area and s["side"] == where for s in out):
            _bad(f"{AREAS[area]} is on there twice.")
        out.append({"area": area, "side": where, "level": int(level)})
    return out or None


def parse_minutes(value) -> Optional[int]:
    if value in (None, ""):
        return None
    minutes = int(_number(value, 600, 0, "the minutes"))
    return minutes or None


def fill(row: models.SwimmerLandSession, body: dict, today: Optional[date] = None) -> None:
    """Checks everything before changing anything on the row."""
    today = today or date.today()
    day = body["date"]
    # A phone just past midnight can be a day ahead of the server
    if day > today + timedelta(days=1):
        _bad("That day hasn't happened yet.")
    if day < today - timedelta(days=400):
        _bad("That's more than a year ago.")
    values = {
        "date": day,
        "part": _pick(body.get("part"), PARTS, "Morning, afternoon or evening?"),
        "kind": _pick(body.get("kind"), KINDS, "Pick what kind of session it was.", needed=True),
        "title": N.tidy(body.get("title"), 60, "the name"),
        "minutes": parse_minutes(body.get("minutes")),
        "set_by": _pick(body.get("set_by"), SET_BY, "Pick who set it."),
        "exercises": parse_exercises(body.get("exercises")),
        "ratings": parse_ratings(body.get("ratings")),
        "soreness": parse_soreness(body.get("soreness")),
        "notes": N.tidy_note(body.get("notes")),
    }
    if not any(values[k] for k in ("title", "minutes", "exercises", "ratings", "soreness", "notes")):
        _bad("Add how long it was, an exercise, a rating or a note first.")
    for key, value in values.items():
        setattr(row, key, value)


# ---------------------------------------------------------------- sharing

FACTS = ("date", "part", "kind", "minutes", "set_by", "exercises", "ratings", "soreness", "load")


def coach_copy(row: models.SwimmerLandSession) -> dict:
    """What the coach reads: the facts, its name and the swimmer's words."""
    out = session_out(row)
    return {k: out[k] for k in (*FACTS, "title", "notes")}


def share(db: DBSession, swimmer: models.Swimmer, row: models.SwimmerLandSession, private: bool) -> list:
    """After a save: copies it to the coach, and to their staff, if it may go. Returns why
    it was held back, if it was. What the coach already had stays as they had it; the
    staff's copy only ever matches something shared now."""
    row.private = private
    state = N.sharing_state(db, swimmer)
    from backend.services import land_coaches
    going = state["land"]["active"] and not private
    seen = not private and (going or bool(land_coaches.links_for(db, swimmer.id)))    # by anyone but them, now or once accepted
    # Names they type are free text too, so they're checked with the notes
    words = " · ".join(x for x in [row.title, *(e["name"] for e in row.exercises), row.notes] if x)
    reasons = side.hold_if_needed(db, words, "land", swimmer.id, row.access_id) if seen else []
    row.held = bool(reasons)
    going = going and not reasons
    db.flush()
    if going:
        row.shared_copy, row.shared_at = coach_copy(row), N.now()
    staff = db.query(models.LandTrainingShared).filter(models.LandTrainingShared.source_id == row.id).first()
    if going and state["land_ai"]["active"]:
        if staff is None:
            staff = models.LandTrainingShared(swimmer_id=swimmer.id, source_id=row.id)
            db.add(staff)
        staff.date, staff.facts = row.date, {k: row.shared_copy[k] for k in FACTS}
    elif staff is not None:
        db.delete(staff)
    return reasons


def remove(db: DBSession, row: models.SwimmerLandSession) -> None:
    """Deletes it. One the coach has already been given is emptied, and only their copy kept."""
    db.query(models.LandTrainingShared).filter(
        models.LandTrainingShared.source_id == row.id).delete(synchronize_session=False)
    if not row.shared_at:
        db.delete(row)
        return
    row.deleted_at = N.now()
    row.title = row.notes = row.minutes = row.set_by = row.ratings = row.soreness = None
    row.exercises = []


def shared_with_coach(db: DBSession, swimmer_id: int, limit: Optional[int] = 30) -> list:
    """The coach's copies, latest first. Never the swimmer's own rows."""
    rows = db.query(models.SwimmerLandSession).filter(
        models.SwimmerLandSession.swimmer_id == swimmer_id, models.SwimmerLandSession.shared_at.isnot(None)).all()
    copies = [{"id": r.id, **r.shared_copy} for r in rows]
    return sorted(copies, key=lambda c: (c["date"], PART_ORDER.get(c["part"], 1), c["id"]), reverse=True)[:limit]


def sync_plan(db: DBSession, swimmer: models.Swimmer) -> None:
    """The staff's copy of what's coming up: sessions set by a land coach and land goals,
    facts only. Written afresh each time, and empty unless the staff may use it."""
    from backend.services import land_coaches
    db.flush()
    db.query(models.LandPlanShared).filter(
        models.LandPlanShared.swimmer_id == swimmer.id).delete(synchronize_session=False)
    if not N.sharing_active(db, swimmer, "land_ai"):
        return
    for s, _ in land_coaches.open_for_swimmer(db, swimmer):
        db.add(models.LandPlanShared(swimmer_id=swimmer.id, kind="set", facts={
            "date": str(s.date) if s.date else None, "kind": s.kind, "minutes": s.minutes, "exercises": s.exercises or []}))
    for g in db.query(models.SwimmerOwnGoal).filter_by(swimmer_id=swimmer.id, kind="land", status="active", held=False):
        db.add(models.LandPlanShared(swimmer_id=swimmer.id, kind="goal", facts={
            "label": g.label, "by_when": g.by_when, "target": g.target}))


# ---------------------------------------------------------------- goals

def parse_target(target) -> Optional[dict]:
    """An exercise and the number they're after: 10 pull-ups, 80 kg x 5, a 60 s plank."""
    if not target:
        return None
    if not isinstance(target, dict):
        _bad("That target couldn't be read.")
    name, measure = N.tidy(target.get("name"), 60, "the exercise name"), MEASURES.get(target.get("measure"))
    if not name or not measure:
        _bad("Pick the exercise the goal is for.")
    limits = {k: (most, places) for k, _, most, places in measure["fields"]}
    best = measure["best"]
    out = {"name": name, "measure": target["measure"],
           "value": _number(target.get("value"), *limits[best], FIELD_WORDS[best])}
    if not out["value"]:
        _bad("Put the number you're aiming for.")
    if target["measure"] == "weight":
        out["reps"] = _number(target.get("reps") or 1, *limits["reps"], FIELD_WORDS["reps"]) or 1
    return out


def goal_progress(target: Optional[dict], logs: list) -> Optional[dict]:
    """How close the log says they are. ``logs`` is (day, exercises) for whatever the
    reader may see. A weight counts only when it was lifted for the reps they're after."""
    if not target:
        return None
    field, key = MEASURES[target["measure"]]["best"], (N.norm(target["name"]), target["measure"])
    done = [(s[field], str(day)) for day, exercises in logs for e in exercises or [] if exercise_key(e) == key
            for s in e["sets"] if s.get("reps", 0) >= (target.get("reps") or 0)]
    if not done:
        return {"best": None, "date": None, "percent": 0, "reached": False}
    best = max(value for value, _ in done)
    return {"best": best, "date": min(day for value, day in done if value == best),
            "percent": min(100, int(best / target["value"] * 100)), "reached": best >= target["value"]}


def own_logs(db: DBSession, swimmer_id: int) -> list:
    return [(r.date, r.exercises) for r in rows_for(db, swimmer_id)]


def coach_logs(db: DBSession, swimmer_id: int) -> list:
    return [(c["date"], c["exercises"]) for c in shared_with_coach(db, swimmer_id, limit=400)]


# ---------------------------------------------------------------- reading back

PART_ORDER = {"am": 0, "pm": 1, "eve": 2}


def load_of(row: models.SwimmerLandSession) -> Optional[int]:
    """Land load: effort (1-5) × minutes. Its own figure, never added to swim load."""
    effort = (row.ratings or {}).get("effort")
    return round(effort * row.minutes) if effort and row.minutes else None


def session_out(row: models.SwimmerLandSession) -> dict:
    return {
        "id": row.id, "date": str(row.date), "part": row.part, "kind": row.kind, "title": row.title,
        "minutes": row.minutes, "set_by": row.set_by, "exercises": row.exercises or [],
        "ratings": row.ratings or {}, "soreness": row.soreness or [], "notes": row.notes, "load": load_of(row),
    }


def own_out(row: models.SwimmerLandSession) -> dict:
    """For the swimmer: with whether their coach has it, or only an earlier version."""
    shared = None if not row.shared_at else "now" if row.shared_copy == coach_copy(row) else "earlier"
    return {**session_out(row), "private": row.private, "held": row.held, "shared": shared}


def routine_out(row: models.SwimmerLandRoutine) -> dict:
    return {"id": row.id, "name": row.name, "kind": row.kind, "minutes": row.minutes, "set_by": row.set_by,
            "exercises": row.exercises or []}


def rows_for(db: DBSession, swimmer_id: int) -> list:
    """Newest first."""
    rows = db.query(models.SwimmerLandSession).filter(models.SwimmerLandSession.swimmer_id == swimmer_id,
                                                      models.SwimmerLandSession.deleted_at.is_(None)).all()
    return sorted(rows, key=lambda r: (r.date, PART_ORDER.get(r.part, 1), r.id), reverse=True)


def exercise_key(exercise: dict) -> tuple:
    return N.norm(exercise["name"]), exercise["measure"]


def last_sets(rows: list) -> list:
    """Every exercise they've done, with its sets from the last time, latest first."""
    seen = {}
    for row in rows:
        for e in row.exercises or []:
            seen.setdefault(exercise_key(e), {**e, "date": str(row.date)})
    return list(seen.values())


def progress(rows: list) -> list:
    """Each exercise over time: the best set of each session, oldest first. Best is the
    most weight (then the most reps), or the most reps, seconds, metres or cm."""
    out = {}
    for row in rows:                                  # newest first, so the latest spelling names it
        today = {}
        for e in row.exercises or []:
            today.setdefault(exercise_key(e), []).append(e)
        for key, same in today.items():
            field = MEASURES[key[1]]["best"]
            best = max((s for e in same for s in e["sets"]), key=lambda s: (s[field], s.get("reps", 0)))
            item = out.setdefault(key, {"name": same[0]["name"], "measure": key[1], "points": []})
            item["points"].append({"session_id": row.id, "date": str(row.date), "value": best[field], "set": best})
    for item in out.values():
        item["points"].reverse()
    return list(out.values())


def weeks(rows: list, today: date) -> list:
    """The last ten weeks, oldest first. `unrated` counts sessions with no load figure
    (no effort or no minutes), so a low week isn't mistaken for an easy one."""
    this = today - timedelta(days=today.weekday())
    out = []
    for back in range(WEEKS - 1, -1, -1):
        monday = this - timedelta(weeks=back)
        mine = [r for r in rows if monday <= r.date < monday + timedelta(days=7)]
        loads = [load_of(r) for r in mine]
        out.append({"week": str(monday), "sessions": len(mine), "minutes": sum(r.minutes or 0 for r in mine),
                    "load": sum(x for x in loads if x), "unrated": sum(1 for x in loads if x is None)})
    return out


def overview(items: list, sets: list, today: date) -> Optional[dict]:
    """Land training's answer to attendance: how often, how long, what kind, and how much
    of what a land coach set got done. Never a percentage turn-up, because nobody has to do
    land work. `items` are {date, kind, minutes}: the swimmer's own rows for them, only the
    shared copies for the coach. `sets` are the set sessions whoever is looking may see."""
    this = today - timedelta(days=today.weekday())
    since = this - timedelta(weeks=OVERVIEW_WEEKS - 1)
    month_ago = today - timedelta(days=28)
    # A set session counts once it's done or skipped, or its day has gone; paused ones never do
    due = []
    for s in sets:
        day = s.date or (s.done_at.date() if s.done_at else None)
        if day and day > month_ago and not (s.status == "open" and (s.paused or day >= today)):
            due.append(s)
    if not items and not due:
        return None
    first = min((i["date"] for i in items), default=today)
    month = [i for i in items if month_ago < i["date"] <= today]
    spread = min(4, max(1, -(-((today - first).days + 1) // 7)))      # weeks so far, up to four
    recent = [i for i in items if i["date"] >= since]
    kinds = Counter(i["kind"] for i in recent)
    weekly = []
    for n in range(OVERVIEW_WEEKS):
        monday = since + timedelta(weeks=n)
        sunday = monday + timedelta(days=6)
        weekly.append({"week": str(monday), "sessions": None if not items or sunday < first
                       else sum(1 for i in recent if monday <= i["date"] <= sunday)})
    return {
        "four_weeks": {"sessions": len(month), "minutes": sum(i["minutes"] or 0 for i in month),
                       "a_week": round(len(month) / spread, 1)},
        "weekly": weekly,
        "kinds": [{"kind": k, "label": KINDS.get(k, k), "sessions": n} for k, n in kinds.most_common()],
        "sets": {"done": sum(1 for s in due if s.status == "done"), "asked": len(due)} if due else None,
    }


def own_overview(db: DBSession, swimmer_id: int, today: date) -> Optional[dict]:
    from backend.services import land_coaches
    rows = [{"date": r.date, "kind": r.kind, "minutes": r.minutes} for r in rows_for(db, swimmer_id)]
    return overview(rows, [s for s, _ in land_coaches.sets_for(db, swimmer_id)], today)


def coach_overview(db: DBSession, swimmer_id: int, today: date) -> Optional[dict]:
    """The same from the coach's copies, so nothing the swimmer kept back is counted."""
    from backend.services import land_coaches
    rows = [{"date": date.fromisoformat(c["date"]), "kind": c["kind"], "minutes": c["minutes"]}
            for c in shared_with_coach(db, swimmer_id, limit=None)]
    return overview(rows, [s for s, _ in land_coaches.sets_for(db, swimmer_id)], today)


def next_gala(db: DBSession, swimmer_id: int, today: date) -> Optional[dict]:
    """The next gala they've said they're going to."""
    found = db.query(models.SwimmerMeetPlan, models.Meet).join(
        models.Meet, models.Meet.id == models.SwimmerMeetPlan.meet_id).filter(
        models.SwimmerMeetPlan.swimmer_id == swimmer_id, models.SwimmerMeetPlan.going.is_(True),
        models.Meet.date >= today).order_by(models.Meet.date, models.Meet.id).first()
    if not found:
        return None
    plan, meet = found
    return {"name": meet.name, "date": str(meet.date), "priority": plan.priority, "days": (meet.date - today).days}


def next_swims(db: DBSession, swimmer: models.Swimmer, rows: list) -> dict:
    """For each land session, the next swim they were in, that day or the two after,
    and the energy they rated before it. With no part of the day, only the days after
    count: we can't tell which came first."""
    if not rows:
        return {}
    found = db.query(models.Session, models.SessionEntry).join(
        models.SessionEntry, models.SessionEntry.session_id == models.Session.id).filter(
        models.SessionEntry.swimmer_id == swimmer.id, models.SessionEntry.attended.is_(True),
        models.Session.date >= min(r.date for r in rows),
        models.Session.date <= max(r.date for r in rows) + timedelta(days=2)).all()
    today = date.today()
    swims = sorted((s for s, _ in found if side.session_visible(s, swimmer, today)),
                   key=lambda s: (s.date, _clock(s.start_time) or 0, s.id))
    energy = {}
    if swims:
        for n in db.query(models.SwimmerNote).filter(
                models.SwimmerNote.swimmer_id == swimmer.id, models.SwimmerNote.deleted_at.is_(None),
                models.SwimmerNote.subject_key.in_([f"session:{s.id}" for s in swims])).order_by(models.SwimmerNote.id):
            if (n.ratings or {}).get("energy_before"):
                energy[n.subject_key] = n.ratings["energy_before"]
    after = {"am": 12 * 60, "pm": 17 * 60}            # a swim that day counts from here
    out = {}
    for row in rows:
        for s in swims:
            start = _clock(s.start_time)
            same_day = s.date == row.date and row.part in after and start is not None and start >= after[row.part]
            if same_day or row.date < s.date <= row.date + timedelta(days=2):
                out[row.id] = {"date": str(s.date), "start_time": s.start_time, "title": s.title,
                               "energy_before": energy.get(f"session:{s.id}")}
                break
    return out


def options() -> dict:
    return {
        "kinds": list(KINDS.items()), "parts": list(PARTS.items()), "set_by": list(SET_BY.items()),
        "areas": list(AREAS.items()),
        "measures": [[k, m["label"], [f[0] for f in m["fields"]]] for k, m in MEASURES.items()],
        "presets": [{"name": n, "measure": m} for n, m in PRESETS],
    }
