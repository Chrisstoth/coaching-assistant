"""The days a gala actually races on.

One gala's paperwork (one timetable, one set of entries) can race over
separate weekends: Saturday-Sunday, then a week of normal training, then the
next Saturday-Sunday. The meet's date and date_to only say where it starts
and ends; the timetable's session dates say which days in between are racing.
Everything that asks "is the gala on this day?", "which weekend is this race
on?" or "is this swimmer away?" asks here, so the staff and the app agree.
"""
from datetime import date, timedelta
from typing import Optional

from sqlalchemy import func

from backend import models

# Race days further apart than this are separate parts of the gala, with
# training in between (Sat 6th and Sat 13th are; Fri 5th and Sun 7th are not).
SPLIT_GAP_DAYS = 3

_WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}


def not_finished(today: date):
    """SQL filter: the gala's last day is today or later (it may have started).
    A gala over three weekends is still coming up after its first weekend."""
    return func.coalesce(models.Meet.date_to, models.Meet.date) >= today


def race_days(meet: "models.Meet") -> list:
    """Every day the gala races, in order: every day from its start to its
    end, less the gaps between timetabled days that are too far apart to be
    one stretch of racing (the weeks between weekends). A timetable still
    being filled in loses no days at either end."""
    timetabled = sorted({s.date for s in (meet.timetable_sessions or []) if s.date})
    if not timetabled:              # no timetable here yet: the club hub's calendar days, when the meet came from there
        timetabled = sorted({date.fromisoformat(d) for d in (getattr(meet, "hub_days", None) or []) if isinstance(d, str)})
    if not meet.date:
        return timetabled
    last = meet.date_to if meet.date_to and meet.date_to >= meet.date else meet.date
    days = set(timetabled)
    span = (last - meet.date).days + 1
    if span <= 120:
        days |= {meet.date + timedelta(days=i) for i in range(span)}
    gaps = [(a, b) for a, b in zip(timetabled, timetabled[1:]) if (b - a).days > SPLIT_GAP_DAYS]
    return sorted(d for d in days if not any(a < d < b for a, b in gaps))


def parts(meet: "models.Meet", days: Optional[list] = None) -> list:
    """The gala's separate stretches of racing, each as a dict:
    {"number", "label", "first", "last", "days"}. One part for a normal gala."""
    days = race_days(meet) if days is None else sorted(set(days))
    runs = []
    for day in days:
        if runs and (day - runs[-1][-1]).days <= SPLIT_GAP_DAYS:
            runs[-1].append(day)
        else:
            runs.append([day])
    weekends = all(d.weekday() >= 4 for run in runs for d in run)
    noun = "Weekend" if weekends else "Part"
    return [{"number": i + 1, "label": f"{noun} {i + 1}" if len(runs) > 1 else None,
             "first": run[0], "last": run[-1], "days": run} for i, run in enumerate(runs)]


def is_split(meet: "models.Meet") -> bool:
    return len(parts(meet)) > 1


def part_of(meet: "models.Meet", day: Optional[date], _parts: Optional[list] = None) -> Optional[dict]:
    """The part of a split gala a day falls in (None for a one-part gala)."""
    if not day:
        return None
    found = _parts if _parts is not None else parts(meet)
    if len(found) < 2:
        return None
    return next((p for p in found if p["first"] <= day <= p["last"]), None)


def part_label(meet: "models.Meet", day: Optional[date], _parts: Optional[list] = None) -> Optional[str]:
    part = part_of(meet, day, _parts)
    return part["label"] if part else None


def _day(day: date, with_month: bool = True) -> str:
    # strftime's %-d is not portable (Windows), so the day number by hand.
    text = f"{day.strftime('%a')} {day.day}"
    return text + (day.strftime(" %b") if with_month else "")


def _span(first: date, last: date) -> str:
    if first == last:
        return _day(first)
    return f"{_day(first, with_month=first.month != last.month)}-{_day(last)}"


def describe(meet: "models.Meet") -> str:
    """How the gala falls in the calendar, in words the staff read.
    'Sat 6-Sun 7 Dec' or 'over three separate weekends: Sat 6-Sun 7 Dec,
    Sat 13-Sun 14 Dec and Sat 20-Sun 21 Dec (normal training in between)'."""
    found = parts(meet)
    if not found:
        return "date not set"
    spans = [_span(p["first"], p["last"]) for p in found]
    if len(found) == 1:
        return spans[0] + f" {found[0]['last'].year}"
    listed = ", ".join(spans[:-1]) + " and " + spans[-1]
    noun = "weekends" if found[0]["label"].startswith("Weekend") else "parts"
    count = _WORDS.get(len(found), str(len(found)))
    return (f"over {count} separate {noun}: {listed} {found[-1]['last'].year} "
            "(one gala's paperwork; the days between are normal training, not racing)")


def swimmer_days(meet: "models.Meet", swimmer_id: int, db) -> Optional[list]:
    """The days one swimmer races at this gala, from their entries on the
    timetable. None when any of their entries isn't placed on the timetable
    (so it can't be told which part they swim)."""
    entries = db.query(models.MeetEntry).filter(
        models.MeetEntry.meet_id == meet.id,
        models.MeetEntry.swimmer_id == swimmer_id,
        models.MeetEntry.status != "withdrawn",
    ).all()
    if not entries:
        return None
    days = set()
    for entry in entries:
        session = entry.meet_event.meet_session if entry.meet_event else None
        if not session or not session.date:
            return None
        days.add(session.date)
    return sorted(days)


def parts_out(meet: "models.Meet") -> list:
    """The parts as JSON for the pages."""
    return [{"number": p["number"], "label": p["label"], "first": p["first"].isoformat(),
             "last": p["last"].isoformat(), "days": [d.isoformat() for d in p["days"]]}
            for p in parts(meet)]


def split_note(meet: "models.Meet") -> str:
    """' | over three separate weekends: ...' for a split gala; '' otherwise.
    For one-line meet listings that already show the start date."""
    return f" | {describe(meet)}" if is_split(meet) else ""


def next_race_day(meet: "models.Meet", on: date) -> Optional[date]:
    """The gala's next race day on or after a date (its first day if it's
    all behind); for counting days to go on a gala already part-raced."""
    days = race_days(meet)
    return next((d for d in days if d >= on), days[0] if days else meet.date)
