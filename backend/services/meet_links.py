"""Tie imported swims to the galas in the app they were swum at.

A results file names galas its own way ("BUCS SC Champs 2026-27 - NE262738"
against "BUCS" in the app), so swims that arrive by import aren't tied to the
gala, and the gala keeps asking for its results. A swim belongs to a gala
when the swimmer was entered at it (an entry or a target), the swim is on one
of the gala's days, the course matches when the gala says which, and, when
the swimmer's events at the gala are known, it is one of them. A swim also
belongs to a gala when the file's name for it is plainly the gala's name
("BUCS Short Course Championships 2026-27" for "BUCS SC") and it was swum
within a few days of the gala's dates, whether or not anyone was entered.

Only swims not yet tied to a gala are touched; a link made any other way is
never moved.
"""
import re
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services.event_normalizer import canonicalize_event

_NOT_SWUM = ("withdrawn", "refunded", "rejected", "scratched")


def _course_of(swim: models.SwimTime) -> Optional[str]:
    course = (swim.course or "").upper()
    if course in ("SCM", "LCM"):
        return course
    event = (swim.event or "").upper()
    return "LCM" if "LCM" in event else "SCM" if "SCM" in event else None


# Short forms galas go by, spelt out so "BUCS SC" and "BUCS Short Course
# Championships 2026-27 - NE262738" read the same.
_SPELT_OUT = {
    "sc": "short course", "scm": "short course", "lc": "long course", "lcm": "long course",
    "champs": "championships", "champ": "championships", "chs": "championships",
    "c'ships": "championships", "cships": "championships", "ch'ships": "championships",
    "nat": "national", "nats": "national", "natl": "national", "nationals": "national",
    "reg": "regional", "regionals": "regional", "uni": "university",
}
# Words that say what kind of gala it is, not which one: a gala called just
# "Open" or "Championships" is not recognised by its name.
_GENERIC = {
    "short", "course", "long", "championships", "championship", "open", "meet", "gala",
    "the", "of", "and", "swimming", "swim", "club", "competition", "level", "series",
}


def _name_words(name: str) -> set:
    words = set()
    for word in re.split(r"[^a-z0-9']+", (name or "").lower()):
        word = word.strip("'")
        # Years ("2026", "26"), licence codes ("ne262738") and other numbers name no gala.
        if not word or any(ch.isdigit() for ch in word):
            continue
        words.update(_SPELT_OUT.get(word, word).split())
    return words


def names_match(gala_name: str, results_name: str) -> bool:
    """Whether a results file's name for a gala is plainly the gala in the app:
    every word of the shorter name is in the longer one, and at least one of
    them says which gala it is (not just "Open" or "Championships")."""
    gala, results = _name_words(gala_name), _name_words(results_name)
    if not gala or not results:
        return False
    shorter, longer = (gala, results) if len(gala) <= len(results) else (results, gala)
    return shorter <= longer and bool(shorter - _GENERIC)


def _link_by_name(db: DBSession, meets: list, swimmer_ids: Optional[set]) -> int:
    """Tie untied swims whose results-file gala name is plainly one gala in the
    app swum around then. A swim two galas could both claim is left alone."""
    claims: dict[int, list] = {}
    swims_by_id = {}
    for meet in meets:
        first, last = _window(meet)
        query = db.query(models.SwimTime).filter(
            models.SwimTime.meet_id.is_(None),
            models.SwimTime.meet.isnot(None),
            models.SwimTime.date.between(first, last),
        )
        if swimmer_ids is not None:
            query = query.filter(models.SwimTime.swimmer_id.in_(list(swimmer_ids)))
        for swim in query.all():
            if meet.course and _course_of(swim) not in (None, meet.course):
                continue
            if names_match(meet.name, swim.meet):
                claims.setdefault(swim.id, []).append(meet)
                swims_by_id[swim.id] = swim
    linked = 0
    for swim_id, claimants in claims.items():
        if len(claimants) == 1:
            swims_by_id[swim_id].meet_id = claimants[0].id
            linked += 1
    return linked


def link_swims_to_meets(db: DBSession, swimmer_ids: Optional[set] = None, today: Optional[date] = None) -> int:
    """Tie untied swims to the galas they were swum at. Returns how many."""
    today = today or date.today()
    meets = db.query(models.Meet).filter(models.Meet.date.isnot(None), models.Meet.date <= today).all()
    linked = _link_by_name(db, meets, swimmer_ids)
    for meet in meets:
        last_day = meet.date_to or meet.date
        # A name results files use for this gala, learnt from the coach.
        if meet.results_names:
            first, last = _window(meet)
            query = db.query(models.SwimTime).filter(
                models.SwimTime.meet_id.is_(None),
                models.SwimTime.meet.in_(list(meet.results_names)),
                models.SwimTime.date.between(first, last),
            )
            if swimmer_ids is not None:
                query = query.filter(models.SwimTime.swimmer_id.in_(list(swimmer_ids)))
            for swim in query.all():
                swim.meet_id = meet.id
                linked += 1
        # Who swam at this gala, and which events, as far as the app knows.
        events: dict[int, set] = {}
        for entry in db.query(models.MeetEntry).filter(models.MeetEntry.meet_id == meet.id).all():
            chosen = events.setdefault(entry.swimmer_id, set())
            if (entry.status or "").lower() not in _NOT_SWUM:
                chosen.add(entry.canonical_event or canonicalize_event(entry.event_name))
        for target in db.query(models.MeetTarget).filter(models.MeetTarget.meet_id == meet.id).all():
            chosen = events.setdefault(target.swimmer_id, set())
            chosen.update(canonicalize_event(event) for event in (target.events or []))
        if swimmer_ids is not None:
            events = {sid: chosen for sid, chosen in events.items() if sid in swimmer_ids}
        if not events:
            continue
        swims = db.query(models.SwimTime).filter(
            models.SwimTime.swimmer_id.in_(list(events)),
            models.SwimTime.meet_id.is_(None),
            models.SwimTime.date.between(meet.date, last_day),
        ).all()
        for swim in swims:
            if meet.course and _course_of(swim) not in (None, meet.course):
                continue
            chosen = events.get(swim.swimmer_id) or set()
            if chosen and canonicalize_event(swim.event or "") not in chosen:
                continue
            swim.meet_id = meet.id
            linked += 1
    if linked:
        db.commit()
    return linked


# ---------------------------------------------------------------------------
# The coach adds swims to a gala by hand
# ---------------------------------------------------------------------------
#
# For a gala the rules above can't place - nobody entered in the app, dates
# a little out - the Results card lists the untied swims from around the
# gala's dates, grouped by what the results file called the gala, and the
# coach picks the right group.

SLACK_DAYS = 3
# How far the coach can look when a results file has the dates wrong.
FAR_DAYS = 60


def _window(meet: models.Meet, slack: int = SLACK_DAYS) -> tuple[date, date]:
    return meet.date - timedelta(days=slack), (meet.date_to or meet.date) + timedelta(days=slack)


def untied_swims_near(db: DBSession, meet: models.Meet, slack: int = SLACK_DAYS) -> list[dict]:
    """Swims tied to no gala from around this gala's dates, grouped by the
    gala name the results file used. A wider slack finds swims whose dates
    are wrong."""
    if not meet.date:
        return []
    first, last = _window(meet, slack)
    near_first, near_last = _window(meet)
    swims = db.query(models.SwimTime).filter(
        models.SwimTime.meet_id.is_(None),
        models.SwimTime.date.between(first, last),
    ).all()
    names = {swimmer.id: swimmer.name for swimmer in db.query(models.Swimmer).filter(
        models.Swimmer.id.in_({swim.swimmer_id for swim in swims})).all()} if swims else {}
    groups: dict[str, dict] = {}
    for swim in swims:
        key = swim.meet or ""
        group = groups.setdefault(key, {
            "results_name": swim.meet, "swims": 0, "swimmers": set(), "courses": set(), "dates": set(),
            "all_dates": [],
        })
        group["swims"] += 1
        group["all_dates"].append(swim.date)
        group["swimmers"].add(names.get(swim.swimmer_id, "?"))
        if _course_of(swim):
            group["courses"].add(_course_of(swim))
        group["dates"].add(swim.date)
    out = [{
        "results_name": group["results_name"],
        "swims": group["swims"],
        "swimmers": sorted(group["swimmers"]),
        "courses": sorted(group["courses"]),
        "first_date": min(group["dates"]).isoformat(),
        "last_date": max(group["dates"]).isoformat(),
        "course_matches": not meet.course or not group["courses"] or group["courses"] == {meet.course},
        # Swum well away from the gala's dates: adding them moves them onto its days.
        "off_dates": sum(1 for day in group["all_dates"] if not near_first <= day <= near_last),
        "name_matches": bool(group["results_name"]) and (
            names_match(meet.name, group["results_name"])
            or group["results_name"] in (meet.results_names or [])
        ),
    } for group in groups.values()]
    out.sort(key=lambda group: (not group["name_matches"], not group["course_matches"],
                                group["off_dates"] > 0, -group["swims"]))
    return out


def tie_named_swims(db: DBSession, meet: models.Meet, results_names: list,
                    slack: int = SLACK_DAYS, day_for=None) -> int:
    """Tie the untied swims the results file filed under these names (around
    this gala's dates) to this gala, and remember the names for next time.
    A swim from well away from the gala's dates had its date wrong: it moves
    to day_for(swim) (the timetable's day) or the gala's first day."""
    if not meet.date:
        raise ValueError("Set the gala's date first.")
    wanted = [name for name in results_names if name]
    want_unnamed = any(not name for name in results_names)
    first, last = _window(meet, slack)
    near_first, near_last = _window(meet)
    swims = db.query(models.SwimTime).filter(
        models.SwimTime.meet_id.is_(None),
        models.SwimTime.date.between(first, last),
    ).all()
    tied = 0
    for swim in swims:
        if (swim.meet in wanted) or (want_unnamed and not swim.meet):
            swim.meet_id = meet.id
            if not near_first <= swim.date <= near_last:
                swim.date = (day_for(swim) if day_for else None) or meet.date
            tied += 1
    if wanted:
        meet.results_names = sorted(set(meet.results_names or []) | set(wanted))
    db.commit()
    return tied


def link_swims_to_meets_on_startup() -> None:
    """Tie swims imported before this existed. Never stops the app starting."""
    from backend.database import SessionLocal
    try:
        with SessionLocal() as db:
            link_swims_to_meets(db)
    except Exception:  # noqa: BLE001
        pass

