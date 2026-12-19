"""Gala answers the app works out exactly, so nobody has to re-type them.

- day_sheet: each day of a gala, session by session, our swimmers' races in
  the order they are swum - what the coach carries on poolside.
- clashes: races of one swimmer too close together to recover between.
- entry_check: who has a qualifying time but is not entered, and who is
  entered without one on record.
- race_compare: one swimmer's latest race beside their best, split by split.

All of it reads the app's own data; none of it changes anything.
"""
from collections import defaultdict
from datetime import date
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import meet_days
from backend.services.event_normalizer import canonicalize_event


def _day(value: Optional[date]) -> Optional[str]:
    return value.strftime("%A %d %B") if value else None


def _minutes(clock: Optional[str]) -> Optional[int]:
    """'09:35' -> 575; None when it is not a clock time."""
    text = (clock or "").strip()
    if ":" not in text:
        return None
    hours, _, mins = text.partition(":")
    try:
        return int(hours) * 60 + int(mins[:2])
    except ValueError:
        return None


def _targets(meet: models.Meet, db: DBSession) -> dict:
    """(swimmer id, canonical event) -> target time, from the gala's target sheet."""
    out = {}
    for row in db.query(models.MeetTarget).filter(models.MeetTarget.meet_id == meet.id).all():
        for event, value in (row.target_times or {}).items():
            if value:
                out[(row.swimmer_id, canonicalize_event(event))] = str(value)
    return out


# ---------------------------------------------------------------------------
# The day sheet
# ---------------------------------------------------------------------------

def day_sheet(meet: models.Meet, db: DBSession, swimmer_id: Optional[int] = None) -> dict:
    """The gala day by day: sessions in order, and in each our swimmers' races in
    event order, with event number, entry time and target. Races whose event is
    not on the timetable yet are listed apart, never guessed onto a day."""
    targets = _targets(meet, db)
    query = db.query(models.MeetEntry).filter(models.MeetEntry.meet_id == meet.id)
    if swimmer_id:
        query = query.filter(models.MeetEntry.swimmer_id == int(swimmer_id))
    by_session = defaultdict(list)
    unplaced = []
    for entry in query.all():
        swimmer = entry.swimmer
        race = {
            "swimmer_id": entry.swimmer_id,
            "swimmer": swimmer.name if swimmer else None,
            "event": entry.event_name,
            "entry_time": entry.entry_time,
            "target": entry.target_time or targets.get((entry.swimmer_id, entry.canonical_event)),
        }
        event = entry.meet_event
        if not event or not event.meet_session:
            unplaced.append(race)
            continue
        race.update({
            "event_number": event.event_number,
            "timetable_name": event.name,
            "round": event.round,
            "time": event.scheduled_time,
            "order": (event.order_index or 0) + 1,
        })
        by_session[event.meet_session_id].append(race)

    sessions = sorted(meet.timetable_sessions, key=lambda s: (s.date or date.max, s.order_index or 0))
    gala_parts = meet_days.parts(meet)
    days, by_day = [], {}
    for session in sessions:
        races = sorted(by_session.get(session.id, []), key=lambda r: (r["order"], r["swimmer"] or ""))
        if swimmer_id and not races:
            continue
        key = session.date
        if key not in by_day:
            by_day[key] = {"date": session.date.isoformat() if session.date else None,
                           "day": _day(session.date) or "Day not set",
                           "weekend": meet_days.part_label(meet, session.date, gala_parts), "sessions": []}
            days.append(by_day[key])
        by_day[key]["sessions"].append({
            "id": session.id,
            "name": session.name,
            "warm_up": session.warm_up_time or None,
            "start": session.start_time or None,
            "events_in_session": len(session.events or []),
            "races": races,
        })
    unplaced.sort(key=lambda r: (r["swimmer"] or "", r["event"]))
    swimmers = {r["swimmer_id"] for day in days for s in day["sessions"] for r in s["races"]}
    swimmers |= {r["swimmer_id"] for r in unplaced}
    return {
        "meet": {"id": meet.id, "name": meet.name, "location": meet.location, "course": meet.course,
                 "first_day": _day(meet.date), "last_day": _day(meet.date_to or meet.date),
                 "when": meet_days.describe(meet),
                 "warm_up_time": meet.warm_up_time},
        "days": days,
        "not_on_timetable": unplaced,
        "swimmer_count": len(swimmers),
        "race_count": sum(len(s["races"]) for d in days for s in d["sessions"]) + len(unplaced),
        "has_timetable": bool(sessions),
    }


# ---------------------------------------------------------------------------
# Clashes
# ---------------------------------------------------------------------------

CLOSE_EVENTS = 3        # this many events apart or fewer in one session is tight
CLOSE_MINUTES = 20      # or this little time between scheduled starts
BUSY_SESSION = 3        # races in one session


def clashes(meet: models.Meet, db: DBSession, swimmer_id: Optional[int] = None) -> dict:
    """Each swimmer's races that are too close to recover between, and sessions
    with a lot of racing. Measured in events between (from the timetable order)
    and, where the timetable gives them, minutes between scheduled starts."""
    sheet = day_sheet(meet, db, swimmer_id)
    found = []
    busy = []
    for day in sheet["days"]:
        for session in day["sessions"]:
            per_swimmer = defaultdict(list)
            for race in session["races"]:
                per_swimmer[race["swimmer_id"]].append(race)
            for sid, races in per_swimmer.items():
                races.sort(key=lambda r: r["order"])
                if len(races) >= BUSY_SESSION:
                    busy.append({"swimmer": races[0]["swimmer"], "day": day["day"], "session": session["name"],
                                 "races": [r["event"] for r in races]})
                for first, second in zip(races, races[1:]):
                    gap = second["order"] - first["order"]
                    start_a, start_b = _minutes(first.get("time")), _minutes(second.get("time"))
                    minutes = start_b - start_a if start_a is not None and start_b is not None else None
                    tight = gap <= CLOSE_EVENTS or (minutes is not None and minutes < CLOSE_MINUTES)
                    if not tight:
                        continue
                    found.append({
                        "swimmer": first["swimmer"], "swimmer_id": sid,
                        "day": day["day"], "session": session["name"],
                        "first": first["event"], "first_number": first.get("event_number"),
                        "second": second["event"], "second_number": second.get("event_number"),
                        "events_between": max(gap - 1, 0),
                        "minutes_between": minutes,
                        "back_to_back": gap == 1,
                    })
    found.sort(key=lambda c: (c["events_between"], c["swimmer"] or ""))
    return {
        "meet": sheet["meet"],
        "clashes": found,
        "busy_sessions": busy,
        "not_on_timetable": sheet["not_on_timetable"],
        "rule": (f"A clash is two races in one session with {CLOSE_EVENTS - 1} or fewer events between, "
                 f"or under {CLOSE_MINUTES} minutes between scheduled starts. A busy session has "
                 f"{BUSY_SESSION} or more races."),
        "has_timetable": sheet["has_timetable"],
    }


# ---------------------------------------------------------------------------
# Entry check
# ---------------------------------------------------------------------------

QUALIFYING = {"qualifying", "automatic"}
CONSIDERED = {"base", "consideration"}


def entry_check(meet: models.Meet, db: DBSession) -> dict:
    """Against the gala's qualifying times: who qualifies but is not entered, who
    is entered without a qualifying time on record, and who needs a time
    converting first."""
    from backend.services.qualification_service import format_time

    sets = [s for s in meet.qualification_sets if s.status != "archived"]
    if not sets:
        return {"meet": {"id": meet.id, "name": meet.name}, "has_standards": False,
                "note": "No qualifying times have been loaded for this gala."}
    set_ids = [s.id for s in sets]
    entered = {(e.swimmer_id, e.canonical_event) for e in
               db.query(models.MeetEntry).filter(models.MeetEntry.meet_id == meet.id).all()}
    rows = db.query(models.QualificationAssessment).filter(
        models.QualificationAssessment.standard_set_id.in_(set_ids)).all()

    best = {}   # (swimmer, event) -> the best standing this swimmer has for it
    rank = {"achieved_qualifying": 0, "achieved_considered": 1, "conversion_required": 2,
            "chasing": 3, "outside": 4, "no_time": 5}
    for row in rows:
        standard = row.standard
        if not standard or not row.swimmer:
            continue
        if row.status == "achieved":
            standing = "achieved_qualifying" if standard.standard_type in QUALIFYING else "achieved_considered"
        else:
            standing = row.status
        key = (row.swimmer_id, standard.canonical_event)
        item = {
            "swimmer": row.swimmer.name, "swimmer_id": row.swimmer_id, "event": standard.canonical_event,
            "standing": standing, "course": standard.course, "standard_type": standard.standard_type,
            "standard": standard.time_display or format_time(standard.time_seconds),
            "best": format_time(row.best_time_seconds) if row.best_time_seconds else None,
            "gap": round(row.gap_seconds, 2) if row.gap_seconds is not None else None,
        }
        if key not in best or rank.get(standing, 9) < rank.get(best[key]["standing"], 9):
            best[key] = item

    not_entered, conversion, unbacked = [], [], []
    for key, item in best.items():
        if key in entered:
            continue
        if item["standing"] in ("achieved_qualifying", "achieved_considered"):
            not_entered.append(item)
        elif item["standing"] == "conversion_required":
            conversion.append(item)
    names = {s.id: s.name for s in db.query(models.Swimmer).filter(
        models.Swimmer.id.in_({sid for sid, _ in entered} or {0})).all()}
    for sid, event in sorted(entered):
        item = best.get((sid, event))
        if item and item["standing"] in ("achieved_qualifying", "achieved_considered"):
            continue
        unbacked.append({
            "swimmer": names.get(sid), "swimmer_id": sid, "event": event,
            "standing": item["standing"] if item else "no_standard",
            "standard": item["standard"] if item else None,
            "best": item["best"] if item else None,
            "gap": item["gap"] if item else None,
        })
    order = lambda r: (r["swimmer"] or "", r["event"])  # noqa: E731
    return {
        "meet": {"id": meet.id, "name": meet.name},
        "has_standards": True,
        "standards": [s.name for s in sets],
        "qualifies_not_entered": sorted(not_entered, key=order),
        "needs_a_conversion": sorted(conversion, key=order),
        "entered_without_a_qualifying_time": sorted(unbacked, key=order),
    }


# ---------------------------------------------------------------------------
# Race compare
# ---------------------------------------------------------------------------

def lap_times(splits, total: Optional[float]) -> Optional[list]:
    """Splits as per-lap times. Stored splits may be per lap or running totals;
    whichever adds up to the final time is the one."""
    values = [float(s) for s in (splits or []) if isinstance(s, (int, float)) and s > 0]
    if len(values) < 2:
        return None
    if total and abs(sum(values) - total) <= 0.6:
        return values
    rising = all(b > a for a, b in zip(values, values[1:]))
    if rising and (not total or abs(values[-1] - total) <= 0.6):
        return [values[0]] + [round(b - a, 2) for a, b in zip(values, values[1:])]
    return values


def race_compare(swimmer: models.Swimmer, event: str, db: DBSession, course: Optional[str] = None,
                 meet_id: Optional[int] = None) -> dict:
    """A swimmer's race (the latest, or the one at a given gala) beside their best
    in the same event and pool, split by split."""
    from backend.services.goals import fmt_time
    from backend.services.target_times import course_of, parse_event, race_event

    distance, stroke = parse_event(event)
    if not distance or not stroke:
        return {"error": f"'{event}' is not an event I can read; say it like '100 Back'."}
    swims = [t for t in db.query(models.SwimTime).filter(models.SwimTime.swimmer_id == swimmer.id).all()
             if race_event(t) == (distance, stroke) and t.time_seconds]
    wanted_course = {"SC": "SCM", "LC": "LCM"}.get((course or "").upper(), (course or "").upper() or None)
    if meet_id:
        at_meet = [t for t in swims if t.meet_id == int(meet_id)]
        if not at_meet:
            return {"error": f"No {distance} {stroke} for {swimmer.name} at that gala."}
        race = min(at_meet, key=lambda t: t.time_seconds)
        wanted_course = wanted_course or course_of(race)
    else:
        pool = [t for t in swims if not wanted_course or course_of(t) == wanted_course]
        if not pool:
            return {"error": f"No {distance} {stroke} times for {swimmer.name}"
                             + (f" in {wanted_course}" if wanted_course else "") + "."}
        race = max(pool, key=lambda t: (t.date or date.min, t.id))
        wanted_course = wanted_course or course_of(race)
    same_pool = [t for t in swims if course_of(t) == wanted_course]
    best = min(same_pool, key=lambda t: (t.time_seconds, t.date or date.max))
    before = [t for t in same_pool if t.id != race.id and (not race.date or not t.date or t.date <= race.date)]
    best_before = min(before, key=lambda t: t.time_seconds) if before else None
    compare_to = best if best.id != race.id else best_before

    def describe(t):
        return {"time": fmt_time(t.time_seconds), "seconds": t.time_seconds,
                "date": t.date.isoformat() if t.date else None, "meet": t.meet, "round": t.round,
                "laps": lap_times(t.splits, t.time_seconds)}

    out = {
        "swimmer": swimmer.name, "swimmer_id": swimmer.id,
        "event": f"{distance} {stroke}", "course": wanted_course,
        "race": describe(race),
        "is_pb": compare_to is None or race.time_seconds <= compare_to.time_seconds,
        "compared_with": describe(compare_to) if compare_to else None,
        "compared_with_label": "PB before this race" if compare_to is best_before and compare_to else "PB",
    }
    if compare_to:
        out["difference"] = round(race.time_seconds - compare_to.time_seconds, 2)
        a, b = out["race"]["laps"], out["compared_with"]["laps"]
        if a and b and len(a) == len(b):
            lap_length = distance // len(a) if distance % len(a) == 0 else None
            out["by_lap"] = [{"lap": i + 1, "to": f"{lap_length * (i + 1)}m" if lap_length else None,
                              "race": round(x, 2), "compared": round(y, 2), "difference": round(x - y, 2)}
                             for i, (x, y) in enumerate(zip(a, b))]
        elif a or b:
            out["note"] = "Splits are only on one of the two races, or at different lengths, so no lap-by-lap."
        else:
            out["note"] = "No splits recorded for these races."
    return out
