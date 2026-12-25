"""Reading tools shared by the chat and the staff.

Each tool reads what a page of the app shows - a gala's timetable and results,
the right-now notes, the sessions in the Session Builder, the registers, what
the staff have raised - so an answer in conversation matches the page. None of
them changes anything.
"""
import json
import re
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import meet_entry_rule


def match_swimmers(name: str, db: DBSession, limit: int = 8) -> list:
    """Active swimmers a spoken or typed name means: a name the register has
    learned ("Olly" is Oliver) first, then forgiving typos and a possessive: 'benedcit' and "benedicts" both find Benedict."""
    from difflib import SequenceMatcher

    swimmers = db.query(models.Swimmer).filter(models.Swimmer.active == True).order_by(models.Swimmer.name).all()
    wanted = " ".join(re.sub(r"[^a-z' -]", " ", (name or "").lower()).split())
    if not wanted:
        return []
    heard = " ".join(re.sub(r"[^a-z0-9]+", " ", wanted).split())
    alias = db.query(models.SwimmerNameAlias).filter(models.SwimmerNameAlias.heard == heard).first()
    learned = [s for s in swimmers if alias and s.id == alias.swimmer_id]
    if learned:
        return learned
    exact = [s for s in swimmers if wanted in s.name.lower()]
    if exact:
        return exact[:limit]
    words = [w for w in re.split(r"[\s-]+", wanted.replace("'s", "")) if len(w) >= 2]
    by_words = [s for s in swimmers if words and all(w in s.name.lower() for w in words)]
    if by_words:
        return by_words[:limit]

    def variants(word):
        return {word, word[:-1]} if word.endswith("s") and len(word) > 3 else {word}

    def score(swimmer):
        parts = swimmer.name.lower().split()
        best = SequenceMatcher(None, wanted, swimmer.name.lower()).ratio()
        for word in words:
            for variant in variants(word):
                for part in parts:
                    best = max(best, SequenceMatcher(None, variant, part).ratio())
        return best

    scored = sorted(((score(s), s) for s in swimmers), key=lambda pair: -pair[0])
    if not scored or scored[0][0] < 0.75:
        return []
    top = scored[0][0]
    return [s for value, s in scored if value >= 0.75 and top - value < 0.05][:limit]


_MEET_WORD_ALIASES = {"nats": "national", "champs": "championship", "champ": "championship"}
_MEET_STOP_WORDS = {"the", "at", "a", "of", "gala", "meet", "swim", "swimming", "open", "and", "2026", "2027"}


def _meet_words(text: str) -> set:
    words = set()
    for word in re.sub(r"[^a-z0-9 ]", " ", (text or "").lower()).split():
        word = _MEET_WORD_ALIASES.get(word, word)
        if len(word) > 4 and word.endswith("s"):
            word = word[:-1]
        if word not in _MEET_STOP_WORDS:
            words.add(word)
    return words


def match_meets(text: str, db: DBSession) -> list:
    """Galas a loosely spoken name means ('winter nationals' finds National
    Winter Champs). Prefers upcoming galas; several means it is unclear."""
    from difflib import SequenceMatcher

    wanted = _meet_words(text)
    if not wanted:
        return []

    def score(meet):
        have = _meet_words(meet.name)
        hits = 0
        for word in wanted:
            if word in have or any(
                len(word) >= 6 and len(other) >= 6 and SequenceMatcher(None, word, other).ratio() >= 0.85
                for other in have
            ):
                hits += 1
        return hits

    meets = db.query(models.Meet).all()
    scored = [(score(m), m) for m in meets]
    best = max((value for value, _ in scored), default=0)
    if best == 0 or best < (len(wanted) + 1) // 2:
        return []
    found = [m for value, m in scored if value == best]
    today = date.today()
    upcoming = sorted(
        (m for m in found if m.date and (m.date_to or m.date) >= today), key=lambda m: m.date,
    )
    if upcoming:
        return upcoming
    # Past galas only: several that match as well as each other are all
    # returned (latest first), so the staff pick from the conversation or ask,
    # rather than this quietly taking one.
    past = sorted((m for m in found if m.date), key=lambda m: m.date, reverse=True)
    return past or found[:1]


def meet_named(text: str, db: DBSession) -> Optional["models.Meet"]:
    """The one gala a whole sentence names, if it plainly names one: every word
    of the gala's name is in it, or at least two are and no other gala comes as
    close. 'who's swimming at the regional qualifier' -> Regional Qualifier."""
    said = _meet_words(text)
    if not said:
        return None
    scored = []
    for meet in db.query(models.Meet).all():
        name = _meet_words(meet.name)
        if not name:
            continue
        hits = len(name & said)
        if hits == len(name) or hits >= 2:
            scored.append((hits / len(name), hits, meet))
    if not scored:
        return None
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    if len(scored) > 1 and scored[0][:2] == scored[1][:2]:
        return None
    return scored[0][2]


def meet_schedule(meet: "models.Meet", db: DBSession, swimmer_id: Optional[int] = None) -> dict:
    """A gala's days and sessions, and each swimmer's races placed on them."""
    def day_label(value):
        return value.strftime("%A %d %B %Y") if value else None

    from backend.services import meet_days
    sessions = sorted(
        meet.timetable_sessions, key=lambda s: (s.date or date.max, s.order_index or 0),
    )
    gala_parts = meet_days.parts(meet)
    query = db.query(models.MeetEntry).filter(models.MeetEntry.meet_id == meet.id)
    if swimmer_id:
        query = query.filter(models.MeetEntry.swimmer_id == int(swimmer_id))
    by_swimmer = {}
    for entry in query.all():
        swimmer = entry.swimmer
        person = by_swimmer.setdefault(entry.swimmer_id, {
            "swimmer_id": entry.swimmer_id,
            "name": swimmer.name if swimmer else None,
            "races": [],
            "not_on_timetable": [],
        })
        session = entry.meet_event.meet_session if entry.meet_event else None
        if not session:
            person["not_on_timetable"].append(entry.event_name)
            continue
        person["races"].append({
            "event": entry.event_name,
            "session": session.name,
            "day": day_label(session.date),
            "weekend": meet_days.part_label(meet, session.date, gala_parts),
            "warm_up": session.warm_up_time or meet.warm_up_time,
            "session_start": session.start_time,
            "event_time": entry.meet_event.scheduled_time,
            "order_in_session": (entry.meet_event.order_index or 0) + 1,
            "entry_time": entry.entry_time,
            "target_time": entry.target_time,
            "_sort": (session.date or date.max, session.order_index or 0, entry.meet_event.order_index or 0),
        })
    swimmers = []
    for person in sorted(by_swimmer.values(), key=lambda p: p["name"] or ""):
        person["races"].sort(key=lambda race: race["_sort"])
        for race in person["races"]:
            race.pop("_sort", None)
        swimmers.append(person)

    last_day = meet.date_to if meet.date_to and meet.date and meet.date_to >= meet.date else meet.date
    result = {
        "meet": {
            "id": meet.id, "name": meet.name, "location": meet.location,
            "course": meet.course, "level": meet.level, "licence_level": meet.licence_level,
            "first_day": day_label(meet.date), "last_day": day_label(last_day),
            "when": meet_days.describe(meet),
            "warm_up_time": meet.warm_up_time,
            "who_can_enter": meet_entry_rule.rule_label(meet) + (f" ({meet.entry_note})" if meet.entry_note else ""),
        },
        "sessions": [
            {"name": s.name, "day": day_label(s.date),
             "weekend": meet_days.part_label(meet, s.date, gala_parts), "warm_up": s.warm_up_time,
             "start": s.start_time, "events": len(s.events or [])}
            for s in sessions
        ],
        "swimmers": swimmers,
    }
    if len(gala_parts) > 1:
        result["note"] = (f"One gala over {len(gala_parts)} separate "
                          f"{'weekends' if gala_parts[0]['label'].startswith('Weekend') else 'parts'}: each race is "
                          "on the weekend shown, and a swimmer is only away on the weekends they race. "
                          "The days between are normal training.")
    if not sessions:
        result["note"] = "No timetable has been added to this gala yet."
    if swimmer_id and not swimmers:
        result["note"] = "This swimmer has no entries at this gala."
    return result


# --- The tools ---------------------------------------------------------------

TOOLS = [
    {
        "name": "get_meet",
        "description": (
            "One gala, past or upcoming: its days, timetable sessions (warm-up and start), "
            "who swims which event in which session, and once swum, the results and relays. "
            "Use for any question about a swimmer's races, entries, schedule or results at a "
            "gala. The gala can be named loosely ('winter nationals'); give swimmer_id or "
            "swimmer to see only one swimmer."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "meet": {"type": "string", "description": "The gala's name exactly as the coach said it - every word, not shortened."},
                "meet_id": {"type": "integer"},
                "swimmer_id": {"type": "integer"},
                "swimmer": {"type": "string", "description": "A swimmer's name as said, typos allowed, when the ID is not known."},
            },
            "required": [],
        },
    },
    {
        "name": "get_right_now",
        "description": (
            "What holds right now, as shown on the Session Builder: injuries, illness and other "
            "right-now notes, plus time away (holidays, exams, galas) in the coming days. For one "
            "swimmer, or the whole squad when swimmer_id is left out."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "swimmer_id": {"type": "integer"},
                "days_ahead": {"type": "integer", "description": "How far ahead to look for time away; default 14."},
            },
            "required": [],
        },
    },
    {
        "name": "get_sessions",
        "description": (
            "Sessions between two dates, past or still to come, as written in the Session "
            "Builder: time, squad, whether it is marked ready, aims and the sets, plus that "
            "week's plan. Use for 'what have I got Thursday', 'what did we do last week'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "date_from": {"type": "string", "description": "YYYY-MM-DD"},
                "date_to": {"type": "string", "description": "YYYY-MM-DD; same as date_from for one day."},
                "squad": {"type": "string"},
            },
            "required": ["date_from"],
        },
    },
    {
        "name": "get_swimmer_distance",
        "description": "How far one swimmer has actually swum: per week and per session, total metres, "
                       "metres an hour, and aerobic, threshold, VO2, anaerobic and kick metres. "
                       "Use it for any question about a swimmer's distance, volume or load.",
        "input_schema": {"type": "object", "properties": {
            "swimmer_id": {"type": "integer"}, "name": {"type": "string"},
            "weeks": {"type": "integer", "description": "How many weeks back, default 4"}}},
    },
    {
        "name": "find_sessions",
        "description": (
            "Search every session by what it is, the same filters the Sessions page has. Combine any of: "
            "written (true = a plan exists, false = nothing written yet), ready, registered, weekday "
            "(0 Monday ... 6 Sunday) and time ('20:30') for a regular slot such as all Monday PM sessions, "
            "group (a training group's name), swimmer (a name) for sessions meant for or involving them, "
            "tag (a session tag such as 'Aerobic', 'Camp', 'Technique'), squad, a date range and free text. "
            "Newest first. Use for 'what Monday PM sessions have I written', 'sessions for the Girls group', "
            "'everything with a technique tag'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "written": {"type": "boolean"}, "ready": {"type": "boolean"}, "registered": {"type": "boolean"},
                "weekday": {"type": "integer"}, "time": {"type": "string", "description": "Start time HH:MM"},
                "group": {"type": "string", "description": "A training group's name"},
                "swimmer": {"type": "string", "description": "A swimmer's name as said"}, "swimmer_id": {"type": "integer"},
                "tag": {"type": "string"}, "squad": {"type": "string"}, "text": {"type": "string"},
                "date_from": {"type": "string", "description": "YYYY-MM-DD"}, "date_to": {"type": "string", "description": "YYYY-MM-DD"},
                "limit": {"type": "integer", "description": "Default 25."},
            },
            "required": [],
        },
    },
    {
        "name": "get_attendance",
        "description": (
            "The whole squad's attendance from the registers over recent days: sessions in, "
            "sessions registered, last time in, and any time away. Use for 'who hasn't been in'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "Default 14."},
                "squad": {"type": "string"},
            },
            "required": [],
        },
    },
    {
        "name": "get_land_training",
        "description": (
            "Land training (gym, circuits, core, mobility...) from the swimmers who chose to share it with the "
            "staff: sessions, exercises, land load against their usual week, soreness and the swims around it. One "
            "swimmer in depth, or a line each for the squad. Never says who doesn't share."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "swimmer_id": {"type": "integer"}, "name": {"type": "string"},
                "squad": {"type": "string"},
            },
            "required": [],
        },
    },
    {
        "name": "get_staff_notes",
        "description": (
            "What the staff (Fiona, Tom, Graham, Erin, Rhys and the others) have raised and not "
            "yet settled: concerns, questions for the coach and changes waiting for a tick. "
            "Optionally for one swimmer."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "swimmer_id": {"type": "integer"},
                "limit": {"type": "integer"},
            },
            "required": [],
        },
    },
]

def _calculate(tool_input: dict, db: DBSession) -> dict:
    from backend.services.swim_calculator import calculate
    return calculate(tool_input)


def _calculator_tool() -> dict:
    from backend.services.swim_calculator import TOOL
    return TOOL


def _get_app_guide(tool_input: dict, db: DBSession) -> dict:
    from backend.services.app_guide import guide
    return guide()


def _app_guide_tool() -> dict:
    from backend.services.app_guide import TOOL
    return TOOL


TOOLS.append(_calculator_tool())
TOOLS.append(_app_guide_tool())

TOOL_NAMES = {tool["name"] for tool in TOOLS}


def _dump(value) -> str:
    return json.dumps(value, default=str, separators=(",", ":"))


def _as_date(value, default: Optional[date] = None) -> Optional[date]:
    if not value:
        return default
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return default


def _day(value: Optional[date]) -> Optional[str]:
    return value.strftime("%a %d %b %Y") if value else None


def run(tool_name: str, tool_input: dict, db: DBSession) -> Optional[str]:
    """Run one of these tools; None when the name is not one of them."""
    if tool_name not in TOOL_NAMES:
        return None
    return _dump(_HANDLERS[tool_name](tool_input or {}, db))


def _get_meet(tool_input: dict, db: DBSession) -> dict:
    meet = None
    if tool_input.get("meet_id"):
        meet = db.get(models.Meet, int(tool_input["meet_id"]))
    if not meet and tool_input.get("meet"):
        candidates = match_meets(str(tool_input["meet"]), db)
        if len(candidates) > 1:
            return {"several_meets_match": [
                {"id": m.id, "name": m.name, "date": m.date, "date_to": m.date_to}
                for m in candidates[:5]
            ], "note": "Ask the coach which, or pick the one the conversation means."}
        meet = candidates[0] if candidates else None
    if not meet:
        return {"error": "no gala matches; call list_meets to see them"}
    swimmer_id = tool_input.get("swimmer_id")
    if not swimmer_id and tool_input.get("swimmer"):
        found = match_swimmers(str(tool_input["swimmer"]), db)
        if len(found) != 1:
            return {"swimmer_matches": [{"id": s.id, "name": s.name} for s in found],
                    "note": "No single swimmer matches that name."}
        swimmer_id = found[0].id
    result = meet_schedule(meet, db, swimmer_id)
    result.update(meet_results(meet, db, swimmer_id))
    return result


def meet_results(meet: "models.Meet", db: DBSession, swimmer_id: Optional[int] = None) -> dict:
    """The swims recorded at a gala, and its relays, once it has been swum."""
    from backend.services.goals import fmt_time
    from backend.services.relays import meet_relays

    query = db.query(models.SwimTime).filter(models.SwimTime.meet_id == meet.id)
    if swimmer_id:
        query = query.filter(models.SwimTime.swimmer_id == int(swimmer_id))
    rows = query.order_by(models.SwimTime.date, models.SwimTime.id).all()
    if not rows:
        return {}
    def was_pb(row) -> Optional[bool]:
        if not row.date:
            return None
        as_fast_before = db.query(models.SwimTime.id).filter(
            models.SwimTime.swimmer_id == row.swimmer_id,
            models.SwimTime.event == row.event,
            models.SwimTime.course == row.course,
            models.SwimTime.date < row.date,
            models.SwimTime.time_seconds <= row.time_seconds,
        ).first()
        return as_fast_before is None

    names = {s.id: s.name for s in db.query(models.Swimmer).filter(
        models.Swimmer.id.in_({row.swimmer_id for row in rows})).all()}
    out = {"results": [
        {"swimmer": names.get(row.swimmer_id), "swimmer_id": row.swimmer_id, "event": row.event,
         "course": row.course, "round": row.round, "day": _day(row.date),
         "time": fmt_time(row.time_seconds), "wa_points": row.wa_points,
         "personal_best": was_pb(row), "splits": row.splits}
        for row in rows[:120]
    ]}
    if not swimmer_id:
        relays = meet_relays(db, meet)
        if relays.get("teams"):
            out["relays"] = [
                {"event": t["relay_event"], "team": t["team"],
                 "time": fmt_time(t["team_time_seconds"]) if t["team_time_seconds"] else None,
                 "legs": [leg.get("swimmer_name") for leg in t["legs"]]}
                for t in relays["teams"]
            ]
    return out


def _get_right_now(tool_input: dict, db: DBSession) -> dict:
    from backend.services import current_notes
    from backend.services.availability import availability_ranges

    today = date.today()
    days = max(1, min(int(tool_input.get("days_ahead") or 14), 60))
    swimmer_id = tool_input.get("swimmer_id")
    if swimmer_id:
        ids = [int(swimmer_id)]
    else:
        ids = [s.id for s in db.query(models.Swimmer).filter(models.Swimmer.active == True).all()]
    notes = current_notes.active_notes(db, ids)
    names = {s.id: s.name for s in db.query(models.Swimmer).filter(models.Swimmer.id.in_(ids)).all()} if ids else {}
    away = []
    for sid, periods in availability_ranges(db, ids, today, today + timedelta(days=days)).items():
        for period in periods:
            away.append((period.get("date_from") or today, names.get(sid) or "", {
                "swimmer": names.get(sid), "swimmer_id": sid, "reason": period.get("reason"),
                "from": _day(period.get("date_from")), "to": _day(period.get("date_to")),
                "detail": (period.get("detail") or "")[:200] or None,
            }))
    away = [item for _, _, item in sorted(away, key=lambda trio: trio[:2])]
    return {
        "today": _day(today),
        "right_now_notes": [
            {"swimmer": n.swimmer.name if n.swimmer else None, "swimmer_id": n.swimmer_id,
             "kind": n.kind, "title": n.title, "detail": (n.detail or "")[:400] or None,
             "impact": (n.impact or "")[:300] or None, "since": _day(n.date_from),
             "until": _day(n.until) or "until the coach clears it"}
            for n in notes
        ],
        "time_away": away[:60],
        "note": None if notes or away else "Nothing current: no injuries, illness, notes or time away.",
    }


def _get_sessions(tool_input: dict, db: DBSession) -> dict:
    from backend.services import session_builder, session_notation as N

    start = _as_date(tool_input.get("date_from"), date.today())
    end = _as_date(tool_input.get("date_to"), start)
    if end < start:
        start, end = end, start
    end = min(end, start + timedelta(days=20))
    query = db.query(models.Session).filter(models.Session.date >= start, models.Session.date <= end)
    if tool_input.get("squad"):
        query = query.filter(models.Session.squad == tool_input["squad"])
    sessions = query.order_by(models.Session.date, models.Session.start_time).all()
    text_limit = 1800 if len(sessions) <= 3 else 700
    out = []
    for s in sessions:
        try:
            builder = session_builder.builder_for(db, s)
            text = N.session_text(builder, builder.get("effSys") or N.DEFAULT_SYS)
            has_sets = any((b.get("items") or []) for b in builder.get("blocks") or [])
        except Exception:  # noqa: BLE001 - an odd old session should not stop the rest
            text, has_sets = "", False
        entries = [e for e in s.entries if e.attended is not None]
        out.append({
            "id": s.id, "day": _day(s.date), "start": s.start_time, "end": s.end_time,
            "squad": s.squad, "title": s.title, "status": s.status,
            "cancel_reason": s.cancel_reason if s.status == "cancelled" else None,
            "ready": bool(s.plan_ready_at), "written": has_sets,
            "focus": s.energy_system_focus, "intent": (s.coach_intent or "")[:300] or None,
            "session": text[:text_limit] if has_sets else None,
            "attended": sum(1 for e in entries if e.attended) if entries else None,
        })
    monday = start - timedelta(days=start.weekday())
    micros = db.query(models.Microcycle).filter(
        models.Microcycle.week_start <= end, models.Microcycle.week_end >= monday,
    ).order_by(models.Microcycle.week_start).all()
    if tool_input.get("squad"):
        micros = [m for m in micros if not m.squad or m.squad == tool_input["squad"]] or micros
    weeks = []
    for micro in micros[:4]:
        weeks.append({
            "label": micro.label, "from": _day(micro.week_start), "to": _day(micro.week_end),
            "squad": micro.squad, "status": micro.status,
            "where_it_sits": (micro.meso_position_note or "")[:240] or None,
            "progression": (micro.progression_note or "")[:240] or None,
            "recovery": (micro.recovery_placement or "")[:200] or None,
            "notes": (micro.notes or "")[:240] or None,
        })
    return {
        "from": _day(start), "to": _day(end), "sessions": out, "week_plan": weeks,
        "note": None if out else "No sessions in the app for those dates.",
    }


def _get_swimmer_distance(tool_input: dict, db: DBSession) -> dict:
    from backend.services.swimmer_load import weekly_load

    swimmer = db.get(models.Swimmer, int(tool_input["swimmer_id"])) if tool_input.get("swimmer_id") else None
    if not swimmer:
        found = match_swimmers(tool_input.get("name") or "", db)
        if len(found) != 1:
            return {"error": "Say which swimmer.", "matches": [{"swimmer_id": s.id, "name": s.name} for s in found]}
        swimmer = found[0]
    weeks = weekly_load(db, swimmer.id, tool_input.get("weeks") or 4)["weeks"]
    # every session for the two latest weeks; totals alone for the older ones
    for i, week in enumerate(weeks):
        sessions = week.pop("session_list")
        if i < 2:
            week["session_list"] = sessions
    return {"swimmer": swimmer.name, "swimmer_id": swimmer.id, "weeks_newest_first": weeks,
            "note": "Metres. Worked out from the register and the written sessions; "
                    "a session without a written plan has no metres."}


def _find_sessions(tool_input: dict, db: DBSession) -> dict:
    from backend.services import session_finder

    group_id, swimmer_id, notes = None, tool_input.get("swimmer_id"), []
    if tool_input.get("group"):
        want = str(tool_input["group"]).strip().lower()
        groups = db.query(models.TrainingGroup).filter(models.TrainingGroup.active.is_(True)).all()
        hit = next((g for g in groups if g.name.lower() == want), None) or next((g for g in groups if want in g.name.lower()), None)
        if hit:
            group_id = hit.id
        else:
            return {"sessions": [], "note": f"No training group called '{tool_input['group']}'.", "groups": [g.name for g in groups]}
    if tool_input.get("swimmer") and not swimmer_id:
        found = match_swimmers(str(tool_input["swimmer"]), db)
        if len(found) == 1:
            swimmer_id = found[0].id
        elif found:
            return {"several_swimmers_match": [{"id": f.id, "name": f.name} for f in found[:5]], "note": "Ask which, or pick the one the conversation means."}
        else:
            return {"sessions": [], "note": f"No swimmer called '{tool_input['swimmer']}'."}
    def flag(key):
        value = tool_input.get(key)
        return value if isinstance(value, bool) else None
    out = session_finder.find(
        db, text=str(tool_input.get("text") or ""), date_from=_as_date(tool_input.get("date_from")), date_to=_as_date(tool_input.get("date_to")),
        squad=str(tool_input.get("squad") or ""), written=flag("written"), ready=flag("ready"), registered=flag("registered"),
        weekday=tool_input.get("weekday") if isinstance(tool_input.get("weekday"), int) else None, time=str(tool_input.get("time") or ""),
        group_id=group_id, swimmer_id=swimmer_id, tag=str(tool_input.get("tag") or ""),
        limit=min(int(tool_input.get("limit") or 25), 60))
    for row in out["sessions"]:
        row["day"] = _day(date.fromisoformat(row["date"]))
    if out["total"] > out["shown"]:
        out["note"] = f"{out['total']} match; the newest {out['shown']} are shown."
    return out


def _get_attendance(tool_input: dict, db: DBSession) -> dict:
    from backend.services.availability import availability_ranges, counts_on_register

    today = date.today()
    days = max(7, min(int(tool_input.get("days") or 14), 90))
    since = today - timedelta(days=days)
    swimmers = db.query(models.Swimmer).filter(models.Swimmer.active == True)
    if tool_input.get("squad"):
        swimmers = swimmers.filter(models.Swimmer.squad == tool_input["squad"])
    swimmers = swimmers.order_by(models.Swimmer.name).all()
    ids = [s.id for s in swimmers]
    rows = db.query(models.SessionEntry, models.Session).join(
        models.Session, models.SessionEntry.session_id == models.Session.id,
    ).filter(
        models.SessionEntry.swimmer_id.in_(ids),
        models.SessionEntry.attended.is_not(None),
        models.Session.status != "cancelled",
        counts_on_register(),
    ).all() if ids else []
    stats = {sid: {"in": 0, "registered": 0, "last_in": None} for sid in ids}
    for entry, session in rows:
        item = stats[entry.swimmer_id]
        if entry.attended and (item["last_in"] is None or session.date > item["last_in"]):
            item["last_in"] = session.date
        if session.date >= since:
            item["registered"] += 1
            item["in"] += 1 if entry.attended else 0
    away = availability_ranges(db, ids, since, today)
    out = []
    for s in swimmers:
        item = stats[s.id]
        out.append({
            "swimmer": s.name, "swimmer_id": s.id, "squad": s.squad,
            "in": item["in"], "registered": item["registered"],
            "last_in": _day(item["last_in"]) or "never on a register",
            "days_since_in": (today - item["last_in"]).days if item["last_in"] else None,
            "away": sorted({p.get("reason") for p in away.get(s.id, []) if p.get("reason")}) or None,
        })
    out.sort(key=lambda r: (-(r["days_since_in"] if r["days_since_in"] is not None else 9999), r["swimmer"]))
    return {"days": days, "since": _day(since), "swimmers": out}


def _get_staff_notes(tool_input: dict, db: DBSession) -> dict:
    from backend.services.staff_room import ROSTER

    limit = max(1, min(int(tool_input.get("limit") or 15), 40))
    query = db.query(models.StaffNote).filter(
        models.StaffNote.status == "open", models.StaffNote.parent_id.is_(None),
    ).order_by(models.StaffNote.created_at.desc())
    rows = query.limit(200).all()
    if tool_input.get("swimmer_id"):
        wanted = int(tool_input["swimmer_id"])
        rows = [n for n in rows if wanted in (n.swimmer_ids or [])]
    out = []
    for note in rows[:limit]:
        role = ROSTER.get(note.role)
        out.append({
            "id": note.id, "who": f"{role.name} ({role.title})" if role else note.role,
            "kind": note.kind, "flag": note.flag, "message": (note.message or "")[:500],
            "question_for_coach": note.question,
            "waiting_for_tick": bool(note.proposed_action) and note.action_status == "proposed",
            "raised": _day(note.created_at.date()) if note.created_at else None,
        })
    return {"open_notes": out, "note": None if out else "Nothing open from the staff."}


def _get_land_training(tool_input: dict, db: DBSession) -> dict:
    from backend.services import land_training

    swimmer = None
    if tool_input.get("swimmer_id") or tool_input.get("name"):
        swimmer = db.get(models.Swimmer, int(tool_input["swimmer_id"])) if tool_input.get("swimmer_id") else None
        if not swimmer:
            found = match_swimmers(tool_input.get("name") or "", db)
            if len(found) != 1:
                return {"error": "Say which swimmer.", "matches": [{"swimmer_id": s.id, "name": s.name} for s in found]}
            swimmer = found[0]
    return land_training.tool_answer(db, swimmer, tool_input.get("squad"))


_HANDLERS = {
    "get_land_training": _get_land_training,
    "get_meet": _get_meet,
    "get_right_now": _get_right_now,
    "get_sessions": _get_sessions,
    "find_sessions": _find_sessions,
    "get_swimmer_distance": _get_swimmer_distance,
    "get_attendance": _get_attendance,
    "get_staff_notes": _get_staff_notes,
    "calculate": _calculate,
    "get_app_guide": _get_app_guide,
}
