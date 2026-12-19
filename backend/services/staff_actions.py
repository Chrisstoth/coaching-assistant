"""What each member of the coaching staff can do, not just say.

Every action is a proposal. A specialist puts one forward with a note; nothing
changes until the coach presses "Do it". Each action goes through the same
code the rest of the app already uses - creating a meet, saving results,
logging an illness - so a staff action has exactly the side effects a coach
doing it by hand would have.

Actions are owned by roles. The physiologist cannot enter a swimmer into a
race; the meet manager cannot change their training load. When the coach
approves an action, one colleague is asked to look at the consequence - results
go to the analyst, an injury goes to the physiologist - so the staff work as a
team rather than a row of separate assistants.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, Optional

from sqlalchemy.orm import Session as DBSession

from backend import models


class ActionError(ValueError):
    """A proposed action that cannot be carried out as written."""


@dataclass(frozen=True)
class ActionSpec:
    type: str
    roles: tuple
    label: str                        # the button: "Add this meet"
    schema: str                       # what the specialist is told to send
    validate: Callable                # (payload, db) -> clean payload; raises ActionError
    describe: Callable                # (clean, db) -> list of plain-language lines
    apply: Callable                   # (clean, db) -> short result sentence
    handoff: Callable                 # (clean, proposer, db) -> (role, topic) or None


# ---------------------------------------------------------------------------
# Small validators
# ---------------------------------------------------------------------------

def _int(value, what: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ActionError(f"{what} is missing or not a number")


def _date(value, what: str, required: bool = True) -> Optional[date]:
    if value in (None, "", "null"):
        if required:
            raise ActionError(f"{what} is missing")
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise ActionError(f"{what} is not a date (YYYY-MM-DD)")


def _text(value, what: str, required: bool = True, limit: int = 500) -> Optional[str]:
    text = str(value).strip() if value not in (None, "null") else ""
    if not text:
        if required:
            raise ActionError(f"{what} is missing")
        return None
    return text[:limit]


def _swimmer(db: DBSession, swimmer_id) -> models.Swimmer:
    sid = _int(swimmer_id, "Swimmer")
    swimmer = db.query(models.Swimmer).filter(models.Swimmer.id == sid).first()
    if not swimmer:
        raise ActionError(f"There is no swimmer with id {sid}")
    return swimmer


def _meet(db: DBSession, meet_id) -> models.Meet:
    mid = _int(meet_id, "Meet")
    meet = db.query(models.Meet).filter(models.Meet.id == mid).first()
    if not meet:
        raise ActionError(f"There is no meet with id {mid}")
    return meet


def _macro(db: DBSession, macro_id) -> models.TrainingMacro:
    mid = _int(macro_id, "Macrocycle")
    macro = db.query(models.TrainingMacro).filter(models.TrainingMacro.id == mid).first()
    if not macro:
        raise ActionError(f"There is no macrocycle with id {mid}")
    return macro


def _pathway(db: DBSession, pathway_id) -> models.PlanningPathway:
    pid = _int(pathway_id, "Pathway")
    pathway = db.query(models.PlanningPathway).filter(models.PlanningPathway.id == pid).first()
    if not pathway:
        raise ActionError(f"There is no pathway with id {pid}")
    return pathway


def _name(db: DBSession, swimmer_id: int) -> str:
    row = db.query(models.Swimmer.name).filter(models.Swimmer.id == swimmer_id).first()
    return row[0] if row else f"swimmer {swimmer_id}"


def _seconds(value) -> Optional[float]:
    from backend.services.importer import parse_time_to_seconds
    try:
        seconds = parse_time_to_seconds(str(value))
    except Exception:
        return None
    return seconds if seconds and seconds > 0 else None


def _fmt(d: Optional[date]) -> str:
    return d.strftime("%d %b %Y") if d else ""


# ---------------------------------------------------------------------------
# Meet Manager
# ---------------------------------------------------------------------------

def _v_create_meet(p, db):
    name = _text(p.get("name"), "Meet name", limit=200)
    start = _date(p.get("start_date"), "Start date")
    end = _date(p.get("end_date"), "End date", required=False)
    if end and end < start:
        raise ActionError("The meet ends before it starts")
    course = (str(p.get("course") or "").upper() or None)
    if course not in (None, "SCM", "LCM"):
        course = None
    level = (str(p.get("level") or "").lower() or None)
    if level not in (None, "club", "county", "regional", "national", "international"):
        level = None
    existing = db.query(models.Meet).filter(models.Meet.date == start).all()
    if any(m.name.strip().lower() == name.lower() for m in existing):
        raise ActionError(f"{name} on {_fmt(start)} is already in the meet list")
    from backend.routers.meets import licence_level
    return {"name": name, "start_date": start.isoformat(),
            "end_date": end.isoformat() if end else None,
            "location": _text(p.get("location"), "Location", required=False, limit=200),
            "course": course, "level": level, "licence_level": licence_level(p.get("licence_level"))}


def _d_create_meet(c, db):
    when = _fmt(date.fromisoformat(c["start_date"]))
    if c["end_date"] and c["end_date"] != c["start_date"]:
        when += f" to {_fmt(date.fromisoformat(c['end_date']))}"
    licence = f"Level {c['licence_level']} licence" if c.get("licence_level") else None
    extra = " · ".join(x for x in (c["course"], c["level"], licence, c["location"]) if x)
    return [f"{c['name']} - {when}" + (f" · {extra}" if extra else "")]


def _a_create_meet(c, db):
    from backend.routers.meets import MeetCreate, create_meet
    meet = create_meet(MeetCreate(
        name=c["name"], start_date=c["start_date"], end_date=c["end_date"],
        location=c["location"], course=c["course"], level=c["level"], licence_level=c.get("licence_level"),
    ), db)
    c["meet_id"] = meet["id"] if isinstance(meet, dict) else getattr(meet, "id", None)
    return f"Added {c['name']} to the meet list."


def _h_create_meet(c, proposer, db):
    return ("planner", f"A new meet was added: {c['name']} starting {c['start_date']}. "
                       "Does it change where the peaks should land or clash with a taper?")


def _v_add_entries(p, db):
    meet = _meet(db, p.get("meet_id"))
    entries = []
    for row in (p.get("entries") or [])[:80]:
        swimmer = _swimmer(db, row.get("swimmer_id"))
        event = _text(row.get("event"), "Event", limit=80)
        priority = str(row.get("priority") or "").upper()[:1] or None
        entries.append({"swimmer_id": swimmer.id, "event": event,
                        "priority": priority if priority in ("A", "B", "C") else None})
    if not entries:
        raise ActionError("No swims to enter")
    return {"meet_id": meet.id, "entries": entries}


def _d_add_entries(c, db):
    meet = _meet(db, c["meet_id"])
    by_swimmer = {}
    for e in c["entries"]:
        by_swimmer.setdefault(e["swimmer_id"], []).append(e["event"])
    return [f"{meet.name}:"] + [f"{_name(db, sid)} - {', '.join(events)}" for sid, events in by_swimmer.items()]


def _a_add_entries(c, db):
    from backend.routers.meets import MeetTargetCreate, add_target
    by_swimmer = {}
    for e in c["entries"]:
        by_swimmer.setdefault(e["swimmer_id"], {"events": [], "priority": None})
        by_swimmer[e["swimmer_id"]]["events"].append(e["event"])
        by_swimmer[e["swimmer_id"]]["priority"] = by_swimmer[e["swimmer_id"]]["priority"] or e["priority"]
    for sid, data in by_swimmer.items():
        existing = db.query(models.MeetTarget).filter(
            models.MeetTarget.meet_id == c["meet_id"], models.MeetTarget.swimmer_id == sid,
        ).first()
        # Add to what the swimmer is already entered in; never drop an entry.
        merged = list(dict.fromkeys([*(existing.events if existing else []), *data["events"]]))
        add_target(c["meet_id"], MeetTargetCreate(swimmer_id=sid, events=merged,
                                                  priority=data["priority"]), db)
    return f"Entered {len(c['entries'])} swim{'s' if len(c['entries']) != 1 else ''}."


def _h_add_entries(c, proposer, db):
    meet = _meet(db, c["meet_id"])
    swims = "; ".join(f"{_name(db, e['swimmer_id'])} {e['event']}" for e in c["entries"][:20])
    return ("analyst", f"Entries were made for {meet.name}: {swims}. "
                       "Are these realistic given each swimmer's times and qualification?")


def _v_record_results(p, db):
    meet = _meet(db, p.get("meet_id"))
    results = []
    for row in (p.get("results") or [])[:120]:
        swimmer = _swimmer(db, row.get("swimmer_id"))
        event = _text(row.get("event"), "Event", limit=80)
        time_text = _text(row.get("time"), "Time", limit=20)
        if _seconds(time_text) is None:
            raise ActionError(f"'{time_text}' for {swimmer.name} is not a readable time")
        round_ = _text(row.get("round"), "Round", required=False, limit=20)
        results.append({"swimmer_id": swimmer.id, "event": event, "time": time_text, "round": round_})
    if not results:
        raise ActionError("No results to record")
    return {"meet_id": meet.id, "results": results}


def _d_record_results(c, db):
    meet = _meet(db, c["meet_id"])
    return [f"{meet.name}:"] + [
        f"{_name(db, r['swimmer_id'])} - {r['event']} {r['time']}" + (f" ({r['round']})" if r["round"] else "")
        for r in c["results"]
    ]


def _a_record_results(c, db):
    from backend.routers.meets import MeetResultRow, MeetResultsSubmit, save_meet_results
    outcome = save_meet_results(c["meet_id"], MeetResultsSubmit(results=[
        MeetResultRow(swimmer_id=r["swimmer_id"], event=r["event"], time=r["time"], round=r["round"])
        for r in c["results"]
    ]), db)
    errors = outcome.get("errors") if isinstance(outcome, dict) else None
    if errors:
        return f"Recorded results, with problems: {'; '.join(errors[:3])}"
    return f"Recorded {len(c['results'])} result{'s' if len(c['results']) != 1 else ''} into each swimmer's history."


def _h_record_results(c, proposer, db):
    meet = _meet(db, c["meet_id"])
    swims = "; ".join(f"{_name(db, r['swimmer_id'])} {r['event']} {r['time']}" for r in c["results"][:20])
    return ("analyst", f"Results were recorded for {meet.name}: {swims}. "
                       "How do they compare with targets, personal bests and qualification?")


# ---------------------------------------------------------------------------
# Physiologist and Swimmer Manager: what is happening to the swimmer
# ---------------------------------------------------------------------------

def _load_event_types():
    from backend.routers.swimmers import LOAD_EVENT_TYPES
    return LOAD_EVENT_TYPES


SEVERITY = {1: "mild", 2: "moderate", 3: "significant"}


def _event_line(ev: models.SwimmerLoadEvent) -> str:
    """'log 42, from 24 Nov, ongoing: knee pain' - enough to tell two logs apart."""
    span = f"from {_fmt(ev.date_from)}" + (f" to {_fmt(ev.date_to)}" if ev.date_to else "")
    state = "ongoing" if not ev.resolved else "resolved"
    return f"log {ev.id}, {span}, {state}" + (f": {ev.description[:80]}" if ev.description else "")


def _same_episode(db: DBSession, swimmer_id: int, event_type: str, start: date,
                  end: Optional[date], ignore: tuple = ()) -> Optional[models.SwimmerLoadEvent]:
    """A log already on the record for the same thing: same type, dates that
    overlap. A log still ongoing overlaps anything from its start onwards."""
    rows = db.query(models.SwimmerLoadEvent).filter(
        models.SwimmerLoadEvent.swimmer_id == swimmer_id,
        models.SwimmerLoadEvent.event_type == event_type,
    ).all()
    new_end = end or start
    for ev in rows:
        if ev.id in ignore:
            continue
        ev_end = None if not ev.resolved else (ev.date_to or ev.date_from)
        if ev_end is None:
            if new_end >= ev.date_from:
                return ev
        elif ev.date_from <= new_end and start <= ev_end:
            return ev
    return None


def _load_event(db: DBSession, event_id) -> models.SwimmerLoadEvent:
    ev = db.query(models.SwimmerLoadEvent).filter(
        models.SwimmerLoadEvent.id == _int(event_id, "Log")).first()
    if not ev:
        raise ActionError("That log is no longer on the record")
    return ev


def _v_log_load_event(p, db):
    swimmer = _swimmer(db, p.get("swimmer_id"))
    event_type = str(p.get("event_type") or "other").lower()
    if event_type not in _load_event_types():
        event_type = "other"
    start = _date(p.get("date_from"), "Start date")
    end = _date(p.get("date_to"), "End date", required=False)
    if end and end < start:
        raise ActionError("It ends before it starts")
    try:
        severity = max(1, min(3, int(p.get("severity") or 2)))
    except (TypeError, ValueError):
        severity = 2
    # One episode, one log. Checked on approval too, so an old card tapped
    # after the same thing was logged another way cannot add it twice.
    existing = _same_episode(db, swimmer.id, event_type, start, end)
    if existing:
        raise ActionError(f"{swimmer.name} already has this {event_type.replace('_', ' ')} logged "
                          f"({_event_line(existing)}) - update that log instead")
    return {"swimmer_id": swimmer.id, "event_type": event_type,
            "date_from": start.isoformat(), "date_to": end.isoformat() if end else None,
            "severity": severity,
            "description": _text(p.get("description"), "Description", limit=400),
            "resolved": bool(p.get("resolved", False))}


def _d_log_load_event(c, db):
    sev = SEVERITY[c["severity"]]
    when = _fmt(date.fromisoformat(c["date_from"])) + (
        f" to {_fmt(date.fromisoformat(c['date_to']))}" if c["date_to"] else "")
    return [f"{_name(db, c['swimmer_id'])}: {c['event_type'].replace('_', ' ')} ({sev}) from {when}",
            c["description"]]


def _a_log_load_event(c, db):
    from backend.routers.swimmers import LoadEventCreate, add_load_event
    add_load_event(c["swimmer_id"], LoadEventCreate(
        event_type=c["event_type"], date_from=date.fromisoformat(c["date_from"]),
        date_to=date.fromisoformat(c["date_to"]) if c["date_to"] else None,
        severity=c["severity"], description=c["description"], resolved=c["resolved"],
    ), db)
    return f"Logged on {_name(db, c['swimmer_id'])}'s record."


def _h_log_load_event(c, proposer, db):
    target = "planner" if proposer == "physiologist" else "physiologist"
    return (target, f"{_name(db, c['swimmer_id'])} now has a {c['event_type']} logged from "
                    f"{c['date_from']}: {c['description']}. What should change in their training?")


def _flag(value) -> Optional[bool]:
    """true/false however it arrives; None for anything else ("omit", null)."""
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("true", "yes", "1"):
        return True
    if text in ("false", "no", "0"):
        return False
    return None


def _v_update_load_event(p, db):
    # The clean form keeps the same keys as the proposal, so it validates
    # again on approval against whatever the log says by then.
    ev = _load_event(db, p.get("event_id"))
    changes = {}
    if p.get("event_type"):
        event_type = str(p["event_type"]).lower()
        if event_type not in _load_event_types():
            raise ActionError(f"'{event_type}' is not a kind of log the app keeps")
        if event_type != ev.event_type:
            changes["event_type"] = event_type
    if p.get("date_from") not in (None, "", "null"):
        start = _date(p["date_from"], "Start date")
        if start != ev.date_from:
            changes["date_from"] = start.isoformat()
    if "date_to" in p:
        end = _date(p.get("date_to"), "End date", required=False)
        if end != ev.date_to:
            changes["date_to"] = end.isoformat() if end else None
    try:
        severity = max(1, min(3, int(p.get("severity"))))
    except (TypeError, ValueError):
        severity = None
    if severity is not None and severity != ev.severity:
        changes["severity"] = severity
    description = _text(p.get("description"), "Description", required=False, limit=400)
    if description and description != (ev.description or ""):
        changes["description"] = description
    resolved = _flag(p.get("resolved"))
    if resolved is not None and resolved != bool(ev.resolved):
        changes["resolved"] = resolved

    start = date.fromisoformat(changes["date_from"]) if "date_from" in changes else ev.date_from
    end_value = changes["date_to"] if "date_to" in changes else (ev.date_to.isoformat() if ev.date_to else None)
    if end_value and date.fromisoformat(end_value) < start:
        raise ActionError("It would end before it starts")

    merge = []
    for other_id in (p.get("merge_event_ids") or [])[:10]:
        other = _load_event(db, other_id)
        if other.swimmer_id != ev.swimmer_id:
            raise ActionError("Only logs for the same swimmer can be merged")
        if other.id != ev.id and other.id not in merge:
            merge.append(other.id)

    if not changes and not merge:
        raise ActionError("Nothing on that log would change")
    return {"event_id": ev.id, "swimmer_id": ev.swimmer_id, **changes, "merge_event_ids": merge,
            "was_type": ev.event_type, "was_from": ev.date_from.isoformat()}


_LOG_FIELDS = ("event_type", "date_from", "date_to", "severity", "description", "resolved")


def _d_update_load_event(c, db):
    name = _name(db, c["swimmer_id"])
    head = (f"{name}: update the {c['was_type'].replace('_', ' ')} log from "
            f"{_fmt(date.fromisoformat(c['was_from']))}")
    bits = []
    if "event_type" in c:
        bits.append(f"now {c['event_type'].replace('_', ' ')}")
    if "date_from" in c:
        bits.append(f"starts {_fmt(date.fromisoformat(c['date_from']))}")
    if "date_to" in c:
        bits.append(f"ends {_fmt(date.fromisoformat(c['date_to']))}" if c["date_to"] else "no end date")
    if "severity" in c:
        bits.append(SEVERITY[c["severity"]])
    if "resolved" in c:
        bits.append("resolved" if c["resolved"] else "ongoing again")
    lines = [head]
    if bits:
        lines.append(", ".join(bits).capitalize())
    if "description" in c:
        lines.append(c["description"])
    if c["merge_event_ids"]:
        others = db.query(models.SwimmerLoadEvent).filter(
            models.SwimmerLoadEvent.id.in_(c["merge_event_ids"])).all()
        count = len(c["merge_event_ids"])
        lines.append(f"Removes {count} duplicate log{'s' if count != 1 else ''}: "
                     + "; ".join(_event_line(o) for o in others))
    return lines


def _a_update_load_event(c, db):
    ev = _load_event(db, c["event_id"])
    for field in _LOG_FIELDS:
        if field not in c:
            continue
        value = c[field]
        if field in ("date_from", "date_to"):
            value = date.fromisoformat(value) if value else None
        setattr(ev, field, value)
    removed = 0
    for other_id in c["merge_event_ids"]:
        other = db.query(models.SwimmerLoadEvent).filter(models.SwimmerLoadEvent.id == other_id).first()
        if other and other.swimmer_id == ev.swimmer_id:
            db.delete(other)
            removed += 1
    db.commit()
    result = f"Updated {_name(db, c['swimmer_id'])}'s log"
    if removed:
        result += f" and removed {removed} duplicate{'s' if removed != 1 else ''}"
    return result + "."


def _h_update_load_event(c, proposer, db):
    if c.get("resolved") is True:
        target = "planner" if proposer == "physiologist" else "physiologist"
        return (target, f"{_name(db, c['swimmer_id'])}'s {c.get('event_type', c['was_type'])} is now marked resolved. "
                        f"How should their return to full training be built?")
    return None


def _v_set_status(p, db):
    swimmer = _swimmer(db, p.get("swimmer_id"))
    status = str(p.get("status") or "").lower()
    if status not in ("active", "injury", "sabbatical"):
        raise ActionError("Status must be active, injury or sabbatical")
    if swimmer.status == status:
        raise ActionError(f"{swimmer.name} is already marked {status}")
    return {"swimmer_id": swimmer.id, "status": status, "was": swimmer.status or "active",
            "reason": _text(p.get("reason"), "Reason", limit=300)}


def _d_set_status(c, db):
    return [f"{_name(db, c['swimmer_id'])}: {c['was']} → {c['status']}", c["reason"]]


def _a_set_status(c, db):
    swimmer = _swimmer(db, c["swimmer_id"])
    swimmer.status = c["status"]
    db.commit()
    return f"{swimmer.name} is now marked {c['status']}."


def _h_set_status(c, proposer, db):
    return ("physiologist", f"{_name(db, c['swimmer_id'])} has gone from {c['was']} to {c['status']}: "
                            f"{c['reason']}. What does that mean for their load and return?")


def _v_add_availability(p, db):
    swimmer = _swimmer(db, p.get("swimmer_id"))
    reason = str(p.get("reason") or "other").lower()
    start = _date(p.get("date_from"), "Start date")
    end = _date(p.get("date_to"), "End date")
    if end < start:
        raise ActionError("It ends before it starts")
    return {"swimmer_id": swimmer.id, "reason": reason, "date_from": start.isoformat(),
            "date_to": end.isoformat(), "notes": _text(p.get("notes"), "Notes", required=False, limit=300)}


def _d_add_availability(c, db):
    return [f"{_name(db, c['swimmer_id'])} unavailable ({c['reason']}) "
            f"{_fmt(date.fromisoformat(c['date_from']))} to {_fmt(date.fromisoformat(c['date_to']))}"
            + (f" - {c['notes']}" if c["notes"] else "")]


def _a_add_availability(c, db):
    from backend.routers.schedule import ExceptionCreate, add_exception
    add_exception(c["swimmer_id"], ExceptionCreate(
        reason=c["reason"], date_from=date.fromisoformat(c["date_from"]),
        date_to=date.fromisoformat(c["date_to"]), notes=c["notes"],
    ), db)
    return f"Added to {_name(db, c['swimmer_id'])}'s availability."


def _h_add_availability(c, proposer, db):
    return ("planner", f"{_name(db, c['swimmer_id'])} is unavailable ({c['reason']}) from "
                       f"{c['date_from']} to {c['date_to']}. Does that hit a key block or meet?")


def _v_coaching_note(p, db):
    ids = [_swimmer(db, sid).id for sid in (p.get("swimmer_ids") or [])[:40]]
    start = _date(p.get("date_from") or date.today().isoformat(), "Start date")
    end = _date(p.get("date_to") or (start + timedelta(weeks=4)).isoformat(), "End date")
    if end < start:
        raise ActionError("It ends before it starts")
    return {"title": _text(p.get("title"), "Title", limit=120), "body": _text(p.get("body"), "Note", limit=1500),
            "swimmer_ids": ids, "date_from": start.isoformat(), "date_to": end.isoformat()}


def _d_coaching_note(c, db):
    who = ", ".join(_name(db, sid) for sid in c["swimmer_ids"]) or "the squad"
    return [f"{c['title']} - {who}, until {_fmt(date.fromisoformat(c['date_to']))}", c["body"]]


def _a_coaching_note(c, db):
    from backend.routers.coaching_notes import CoachingNoteCreate, create_coaching_note
    create_coaching_note(CoachingNoteCreate(
        title=c["title"], body=c["body"], swimmer_ids=c["swimmer_ids"],
        swimmer_names=[_name(db, sid) for sid in c["swimmer_ids"]],
        date_from=date.fromisoformat(c["date_from"]), date_to=date.fromisoformat(c["date_to"]),
    ), db)
    return "Coaching note added."


# ---------------------------------------------------------------------------
# Planner and Physiologist: the shape of the load
# ---------------------------------------------------------------------------

def _v_adjust_week_load(p, db):
    macro = _macro(db, p.get("macro_id"))
    pathway_id = p.get("pathway_id")
    if pathway_id not in (None, "", "null"):
        pathway = _pathway(db, pathway_id)
        if pathway.macro_id != macro.id:
            raise ActionError("That pathway belongs to a different macrocycle")
        pathway_id = pathway.id
    else:
        pathway_id = None
    weeks = []
    for row in (p.get("weeks") or [])[:30]:
        start = _date(row.get("week_start"), "Week")
        start = start - timedelta(days=start.weekday())
        if start + timedelta(days=6) < macro.date_from or start > macro.date_to:
            raise ActionError(f"The week of {_fmt(start)} is outside {macro.name}")
        value = _int(row.get("overall"), "Load")
        weeks.append({"week_start": start.isoformat(), "overall": max(0, min(100, value)),
                      "note": _text(row.get("note"), "Note", required=False, limit=200)})
    if not weeks:
        raise ActionError("No weeks to change")
    return {"macro_id": macro.id, "pathway_id": pathway_id, "weeks": weeks}


def _d_adjust_week_load(c, db):
    lines = []
    current = {
        p.week_start.isoformat(): p.overall for p in db.query(models.SeasonLoadPoint).filter(
            models.SeasonLoadPoint.macro_id == c["macro_id"],
            models.SeasonLoadPoint.pathway_id == c["pathway_id"],
        ).all()
    }
    if c["pathway_id"]:
        lines.append(f"Pathway: {_pathway(db, c['pathway_id']).name}")
    for w in c["weeks"]:
        was = current.get(w["week_start"])
        change = f"{was} → {w['overall']}" if was is not None else f"set to {w['overall']}"
        lines.append(f"Week of {_fmt(date.fromisoformat(w['week_start']))}: {change}"
                     + (f" ({w['note']})" if w["note"] else ""))
    return lines


def _a_adjust_week_load(c, db):
    from backend.routers.season import LoadProfileIn, LoadWeekIn, put_load_profile
    put_load_profile(LoadProfileIn(
        macro_id=c["macro_id"], pathway_id=c["pathway_id"], source="ai",
        weeks=[LoadWeekIn(week_start=date.fromisoformat(w["week_start"]), overall=w["overall"], note=w["note"])
               for w in c["weeks"]],
    ), db)
    return f"Updated {len(c['weeks'])} week{'s' if len(c['weeks']) != 1 else ''} of planned load."


def _h_adjust_week_load(c, proposer, db):
    target = "physiologist" if proposer == "planner" else "planner"
    weeks = ", ".join(f"{w['week_start']} {w['overall']}" for w in c["weeks"])
    return (target, f"Planned weekly load was changed: {weeks}. Does the new shape hold together?")


PHASES = ("base", "build", "peak", "taper", "competition", "recovery", "transition")


def _v_add_block(p, db):
    macro = _macro(db, p.get("macro_id"))
    start = _date(p.get("date_from"), "Start date")
    end = _date(p.get("date_to"), "End date")
    if end < start:
        raise ActionError("The block ends before it starts")
    if start < macro.date_from or end > macro.date_to:
        raise ActionError(f"The block must sit inside {macro.name} ({_fmt(macro.date_from)} to {_fmt(macro.date_to)})")
    phase = str(p.get("phase_type") or "").lower()
    if phase not in PHASES:
        raise ActionError(f"Phase must be one of {', '.join(PHASES)}")
    clash = db.query(models.SeasonBlock).filter(
        models.SeasonBlock.macro_id == macro.id,
        models.SeasonBlock.date_from <= end, models.SeasonBlock.date_to >= start,
    ).first()
    if clash:
        raise ActionError(f"It overlaps {clash.name} ({_fmt(clash.date_from)} to {_fmt(clash.date_to)})")
    return {"macro_id": macro.id, "name": _text(p.get("name"), "Block name", limit=120), "phase_type": phase,
            "date_from": start.isoformat(), "date_to": end.isoformat(),
            "notes": _text(p.get("notes"), "Notes", required=False, limit=500)}


def _d_add_block(c, db):
    macro = _macro(db, c["macro_id"])
    return [f"{c['name']} ({c['phase_type']}) in {macro.name}: "
            f"{_fmt(date.fromisoformat(c['date_from']))} to {_fmt(date.fromisoformat(c['date_to']))}",
            c["notes"] or ""]


def _a_add_block(c, db):
    from backend.routers.season import BlockIn, create_block
    create_block(BlockIn(macro_id=c["macro_id"], name=c["name"], phase_type=c["phase_type"],
                         date_from=date.fromisoformat(c["date_from"]),
                         date_to=date.fromisoformat(c["date_to"]), notes=c["notes"]), db)
    return f"Added {c['name']} to the plan."


def _h_add_block(c, proposer, db):
    return ("physiologist", f"A {c['phase_type']} block '{c['name']}' was added from {c['date_from']} "
                            f"to {c['date_to']}. Is that loading sensible for this squad?")


# ---------------------------------------------------------------------------
# Pathways: who is aiming at what
# ---------------------------------------------------------------------------

QUAL = ("qualified", "close", "not_qualified", "unknown")


def _v_move_pathway(p, db):
    swimmer = _swimmer(db, p.get("swimmer_id"))
    pathway = _pathway(db, p.get("to_pathway_id"))
    if not pathway.active:
        raise ActionError(f"The {pathway.name} pathway is not active")
    already = db.query(models.PathwayMembership).filter(
        models.PathwayMembership.pathway_id == pathway.id,
        models.PathwayMembership.swimmer_id == swimmer.id,
        models.PathwayMembership.active.is_(True),
    ).first()
    if already:
        raise ActionError(f"{swimmer.name} is already on {pathway.name}")
    status = str(p.get("qualification_status") or "unknown").lower()
    when = _date(p.get("date_from"), "Start date", required=False) or date.today()
    return {"swimmer_id": swimmer.id, "to_pathway_id": pathway.id,
            "qualification_status": status if status in QUAL else "unknown",
            "date_from": when.isoformat(),
            "reason": _text(p.get("reason"), "Reason", limit=300)}


def _d_move_pathway(c, db):
    pathway = _pathway(db, c["to_pathway_id"])
    current = db.query(models.PathwayMembership).join(models.PlanningPathway).filter(
        models.PathwayMembership.swimmer_id == c["swimmer_id"],
        models.PathwayMembership.active.is_(True),
        models.PlanningPathway.macro_id == pathway.macro_id,
    ).first()
    frm = f" from {current.pathway.name}" if current else ""
    target = f" (aiming at {pathway.primary_meet.name})" if pathway.primary_meet else ""
    when = date.fromisoformat(c.get("date_from") or date.today().isoformat())
    start = f", starting {_fmt(when)}" if when > date.today() else ""
    return [f"Move {_name(db, c['swimmer_id'])}{frm} to {pathway.name}{target}{start}", c["reason"]]


def _a_move_pathway(c, db):
    from backend.services.planning_engine import refresh_macro
    pathway = _pathway(db, c["to_pathway_id"])
    from backend.services.pathways import close_others
    when = date.fromisoformat(c.get("date_from") or date.today().isoformat())
    # One route per swimmer at a time: from the start date the old one ends.
    close_others(db, c["swimmer_id"], pathway, when)
    db.add(models.PathwayMembership(
        pathway_id=pathway.id, swimmer_id=c["swimmer_id"], date_from=when,
        qualification_status=c["qualification_status"], notes=c["reason"], active=True,
    ))
    db.commit()
    try:
        refresh_macro(pathway.macro_id, db)
    except Exception:
        pass
    return f"{_name(db, c['swimmer_id'])} is now on {pathway.name}."


def _h_move_pathway(c, proposer, db):
    pathway = _pathway(db, c["to_pathway_id"])
    target = pathway.primary_meet.name if pathway.primary_meet else "no set target"
    return ("meets", f"{_name(db, c['swimmer_id'])} moved to the {pathway.name} pathway, aiming at {target}. "
                     "Do their meet entries still fit?")


def _v_qualification(p, db):
    swimmer = _swimmer(db, p.get("swimmer_id"))
    pathway = _pathway(db, p.get("pathway_id"))
    member = db.query(models.PathwayMembership).filter(
        models.PathwayMembership.pathway_id == pathway.id,
        models.PathwayMembership.swimmer_id == swimmer.id,
        models.PathwayMembership.active.is_(True),
    ).first()
    if not member:
        raise ActionError(f"{swimmer.name} is not on {pathway.name}")
    status = str(p.get("status") or "").lower()
    if status not in QUAL:
        raise ActionError(f"Status must be one of {', '.join(QUAL)}")
    if (member.qualification_status or "unknown") == status:
        raise ActionError(f"{swimmer.name} is already {status}")
    return {"swimmer_id": swimmer.id, "pathway_id": pathway.id, "status": status,
            "was": member.qualification_status or "unknown",
            "reason": _text(p.get("reason"), "Reason", limit=300)}


def _d_qualification(c, db):
    return [f"{_name(db, c['swimmer_id'])} on {_pathway(db, c['pathway_id']).name}: "
            f"{c['was'].replace('_', ' ')} → {c['status'].replace('_', ' ')}", c["reason"]]


def _a_qualification(c, db):
    member = db.query(models.PathwayMembership).filter(
        models.PathwayMembership.pathway_id == c["pathway_id"],
        models.PathwayMembership.swimmer_id == c["swimmer_id"],
        models.PathwayMembership.active.is_(True),
    ).first()
    if not member:
        raise ActionError("That swimmer is no longer on the pathway")
    member.qualification_status = c["status"]
    db.commit()
    return f"{_name(db, c['swimmer_id'])} marked {c['status'].replace('_', ' ')}."


def _h_qualification(c, proposer, db):
    if c["status"] != "not_qualified":
        return None
    return ("planner", f"{_name(db, c['swimmer_id'])} is now not qualified for their pathway target. "
                       "Should they branch to the fallback route?")


# ---------------------------------------------------------------------------
# Performance Analyst: targets
# ---------------------------------------------------------------------------

def _v_time_target(p, db):
    swimmer = _swimmer(db, p.get("swimmer_id"))
    seconds = _seconds(p.get("target_time"))
    if seconds is None:
        raise ActionError("The target time is not readable")
    distance = p.get("distance")
    return {"swimmer_id": swimmer.id, "label": _text(p.get("label"), "Label", limit=120),
            "distance": _int(distance, "Distance") if distance not in (None, "") else None,
            "stroke": _text(p.get("stroke"), "Stroke", required=False, limit=30),
            "effort": _text(p.get("effort"), "Effort", required=False, limit=30),
            "target_time": str(p.get("target_time")), "target_time_seconds": seconds,
            "deadline": (_date(p.get("deadline"), "Deadline", required=False) or None) and str(p.get("deadline"))[:10],
            "description": _text(p.get("reason"), "Reason", required=False, limit=400)}


def _d_time_target(c, db):
    by = f" by {_fmt(date.fromisoformat(c['deadline']))}" if c["deadline"] else ""
    return [f"{_name(db, c['swimmer_id'])}: {c['label']} - {c['target_time']}{by}", c["description"] or ""]


def _a_time_target(c, db):
    from backend.routers.benchmarks import TargetIn, create_target
    create_target(TargetIn(
        swimmer_id=c["swimmer_id"], label=c["label"], description=c["description"],
        distance=c["distance"], stroke=c["stroke"], effort=c["effort"],
        target_time_seconds=c["target_time_seconds"],
        deadline=date.fromisoformat(c["deadline"]) if c["deadline"] else None,
    ), db)
    return f"Target set for {_name(db, c['swimmer_id'])}."


def _v_meet_target_times(p, db):
    meet = _meet(db, p.get("meet_id"))
    swimmer = _swimmer(db, p.get("swimmer_id"))
    times = {}
    for event, value in (p.get("target_times") or {}).items():
        if _seconds(value) is None:
            raise ActionError(f"'{value}' for {event} is not a readable time")
        times[str(event)[:80]] = str(value)[:20]
    if not times:
        raise ActionError("No target times given")
    return {"meet_id": meet.id, "swimmer_id": swimmer.id, "target_times": times}


def _d_meet_target_times(c, db):
    return [f"{_name(db, c['swimmer_id'])} at {_meet(db, c['meet_id']).name}:"] + [
        f"{event} - {value}" for event, value in c["target_times"].items()]


def _a_meet_target_times(c, db):
    from backend.routers.meets import MeetTargetCreate, add_target
    existing = db.query(models.MeetTarget).filter(
        models.MeetTarget.meet_id == c["meet_id"], models.MeetTarget.swimmer_id == c["swimmer_id"],
    ).first()
    times = {**((existing.target_times or {}) if existing else {}), **c["target_times"]}
    events = list(dict.fromkeys([*((existing.events or []) if existing else []), *c["target_times"].keys()]))
    add_target(c["meet_id"], MeetTargetCreate(swimmer_id=c["swimmer_id"], events=events, target_times=times), db)
    return f"Target times set for {_name(db, c['swimmer_id'])}."


def _v_move_group(p, db):
    from backend.services import groups as gs
    swimmer = _swimmer(db, p.get("swimmer_id"))
    group = None
    if p.get("group_id") not in (None, "", "null"):
        gid = _int(p.get("group_id"), "Group")
        group = db.query(models.TrainingGroup).filter(
            models.TrainingGroup.id == gid, models.TrainingGroup.active.is_(True)).first()
        if not group:
            raise ActionError(f"There is no training group with id {gid}")
    when = _date(p.get("date_from"), "Start date", required=False) or date.today()
    current = gs.group_of(db, swimmer.id, when)
    if group and current and current.id == group.id:
        raise ActionError(f"{swimmer.name} is already in {group.name} from then")
    if not group and not current:
        raise ActionError(f"{swimmer.name} is not in a group then")
    return {"swimmer_id": swimmer.id, "group_id": group.id if group else None,
            "group_name": group.name if group else None, "was": current.name if current else None,
            "date_from": when.isoformat(), "reason": _text(p.get("reason"), "Reason", limit=300)}


def _d_move_group(c, db):
    return [f"{_name(db, c['swimmer_id'])}: {c['was'] or 'no group'} → {c['group_name'] or 'no group'} "
            f"from {_fmt(date.fromisoformat(c['date_from']))}", c["reason"],
            "Weeks before then keep their old group."]


def _a_move_group(c, db):
    from backend.services import groups as gs
    gs.move(db, c["swimmer_id"], c["group_id"], date.fromisoformat(c["date_from"]), c["reason"])
    db.commit()
    where = f"moves to {c['group_name']}" if c["group_name"] else "leaves their group"
    return f"{_name(db, c['swimmer_id'])} {where} from {_fmt(date.fromisoformat(c['date_from']))}."


def _h_move_group(c, proposer, db):
    return ("planner", f"{_name(db, c['swimmer_id'])} moves from {c['was'] or 'no group'} to "
                       f"{c['group_name'] or 'no group'} from {c['date_from']}: {c['reason']}. "
                       "Does the timing suit the plan, and how should their load step?")


def _no_handoff(c, proposer, db):
    return None


# A swimmer's usual sessions (the Schedule page's list), when the register says otherwise
def _v_usual_session(p, db):
    from backend.services.usual_sessions import find_slot
    swimmer = _swimmer(db, p.get("swimmer_id"))
    slot = find_slot(db, p.get("slot_id"))
    if not slot:
        raise ActionError("That session isn't on the timetable any more")
    return {"swimmer_id": swimmer.id, "slot_id": slot.id, "attend": bool(p.get("attend")),
            "reason": _text(p.get("reason"), "Reason", required=False) or ""}


def _d_usual_session(c, db):
    from backend.services.usual_sessions import slot_name
    where = slot_name(db.get(models.PoolSlot, c["slot_id"]))
    verb = "Add" if c["attend"] else "Take"
    return [f"{verb} {where} {'to' if c['attend'] else 'off'} {_name(db, c['swimmer_id'])}'s usual sessions", c["reason"],
            "The register and the season plan follow the new list."]


def _a_usual_session(c, db):
    from backend.services.usual_sessions import set_usual, slot_name
    set_usual(db, c["swimmer_id"], c["slot_id"], c["attend"])
    db.commit()
    where = slot_name(db.get(models.PoolSlot, c["slot_id"]))
    return f"{where} is {'now' if c['attend'] else 'no longer'} one of {_name(db, c['swimmer_id'])}'s usual sessions."


# ---------------------------------------------------------------------------
# Meet Manager: taking swims back out
# ---------------------------------------------------------------------------

def _v_withdraw_entries(p, db):
    from backend.services.event_normalizer import canonicalize_event
    meet = _meet(db, p.get("meet_id"))
    out = []
    for row in (p.get("entries") or [])[:80]:
        swimmer = _swimmer(db, row.get("swimmer_id"))
        wanted = canonicalize_event(_text(row.get("event"), "Event", limit=80))
        target = db.query(models.MeetTarget).filter(
            models.MeetTarget.meet_id == meet.id, models.MeetTarget.swimmer_id == swimmer.id,
        ).first()
        entered = next((e for e in (target.events if target else []) or [] if canonicalize_event(e) == wanted), None)
        if not entered:
            raise ActionError(f"{swimmer.name} isn't entered in {row.get('event')} at {meet.name}")
        out.append({"swimmer_id": swimmer.id, "event": entered})
    if not out:
        raise ActionError("No swims to take out")
    return {"meet_id": meet.id, "entries": out}


def _d_withdraw_entries(c, db):
    meet = _meet(db, c["meet_id"])
    by_swimmer = {}
    for e in c["entries"]:
        by_swimmer.setdefault(e["swimmer_id"], []).append(e["event"])
    return [f"Take out of {meet.name}:"] + [f"{_name(db, sid)} - {', '.join(events)}" for sid, events in by_swimmer.items()]


def _a_withdraw_entries(c, db):
    from backend.routers.meets import MeetTargetCreate, add_target, remove_target
    by_swimmer = {}
    for e in c["entries"]:
        by_swimmer.setdefault(e["swimmer_id"], set()).add(e["event"])
    for sid, events in by_swimmer.items():
        target = db.query(models.MeetTarget).filter(
            models.MeetTarget.meet_id == c["meet_id"], models.MeetTarget.swimmer_id == sid,
        ).first()
        if not target:
            continue
        left = [e for e in target.events or [] if e not in events]
        if left:
            add_target(c["meet_id"], MeetTargetCreate(swimmer_id=sid, events=left), db)
        else:
            remove_target(c["meet_id"], target.id, db)
    n = len(c["entries"])
    return f"Took {n} swim{'s' if n != 1 else ''} out."


# ---------------------------------------------------------------------------
# Right-now notes: injuries, illness and anything else that holds today
# ---------------------------------------------------------------------------

def _v_right_now_note(p, db):
    from backend.services.current_notes import KINDS
    swimmer = _swimmer(db, p.get("swimmer_id"))
    kind = str(p.get("kind") or "other").lower()
    start = _date(p.get("date_from"), "Start", required=False) or date.today()
    until = _date(p.get("until"), "Until", required=False)
    if until and until < start:
        raise ActionError("It ends before it starts")
    return {"swimmer_id": swimmer.id, "kind": kind if kind in KINDS else "other",
            "title": _text(p.get("title"), "What it is", limit=80),
            "detail": _text(p.get("detail"), "Detail", required=False, limit=1000),
            "impact": _text(p.get("impact"), "What it means for training", required=False, limit=1000),
            "date_from": start.isoformat(), "until": until.isoformat() if until else None}


def _d_right_now_note(c, db):
    until = f" until {_fmt(date.fromisoformat(c['until']))}" if c["until"] else " until you clear it"
    return [f"{_name(db, c['swimmer_id'])}: {c['kind']} - {c['title']}, from {_fmt(date.fromisoformat(c['date_from']))}{until}",
            c["impact"] or c["detail"] or "",
            "It shows on the Session Builder for any session they are in."]


def _a_right_now_note(c, db):
    from backend.services import current_notes
    current_notes.create(db, c["swimmer_id"], c["kind"], c["title"], detail=c["detail"], impact=c["impact"],
                         date_from=c["date_from"], until=c["until"])
    db.commit()
    return f"Noted for {_name(db, c['swimmer_id'])}: {c['title']}."


def _h_right_now_note(c, proposer, db):
    if c["kind"] not in ("injury", "illness"):
        return None
    other = "manager" if proposer == "physiologist" else "physiologist"
    return (other, f"{_name(db, c['swimmer_id'])} now has a right-now note: {c['kind']}, {c['title']}. "
                   f"{c['impact'] or ''} Anything that changes for them from your side?")


def _v_clear_right_now_note(p, db):
    from backend.services.current_notes import is_active
    note = db.get(models.SwimmerCurrentNote, _int(p.get("note_id"), "Note"))
    if not note:
        raise ActionError("That right-now note isn't there any more")
    if not is_active(note):
        raise ActionError(f"{_name(db, note.swimmer_id)}'s note '{note.title}' is already cleared")
    return {"note_id": note.id, "swimmer_id": note.swimmer_id, "title": note.title,
            "why": _text(p.get("why"), "Why", required=False, limit=300)}


def _d_clear_right_now_note(c, db):
    return [f"Clear {_name(db, c['swimmer_id'])}'s note: {c['title']}", c["why"] or ""]


def _a_clear_right_now_note(c, db):
    from backend.services import current_notes
    current_notes.clear(db, db.get(models.SwimmerCurrentNote, c["note_id"]), c["why"])
    db.commit()
    return f"Cleared {_name(db, c['swimmer_id'])}'s note: {c['title']}."


# ---------------------------------------------------------------------------
# Goals: the one list on the swimmer's page, the Season Planner and the athlete plan
# ---------------------------------------------------------------------------

def _v_goal(p, db):
    swimmer = _swimmer(db, p.get("swimmer_id"))
    seconds = None
    if p.get("target_time") not in (None, "", "null"):
        seconds = _seconds(p.get("target_time"))
        if seconds is None:
            raise ActionError("The target time is not readable")
    meet_id = None
    if p.get("meet_id") not in (None, "", "null"):
        meet_id = _meet(db, p.get("meet_id")).id
    course = str(p.get("course") or "").upper()[:2] or None
    text = _text(p.get("text"), "The goal", required=False, limit=300)
    event = _text(p.get("event"), "Event", required=False, limit=40)
    if not text and not event:
        raise ActionError("Say what the goal is")
    return {"swimmer_id": swimmer.id, "text": text or "", "event": event,
            "target_time": str(p.get("target_time")) if seconds else None, "target_time_seconds": seconds,
            "course": course if course in ("SC", "LC") else None, "meet_id": meet_id,
            "deadline": (_date(p.get("deadline"), "Deadline", required=False) or None) and str(p.get("deadline"))[:10]}


def _d_goal(c, db):
    race = " ".join(x for x in (c["event"], c["target_time"], c["course"]) if x)
    meet = db.get(models.Meet, c["meet_id"]) if c["meet_id"] else None
    when = f" at {meet.name}" if meet else (f" by {_fmt(date.fromisoformat(c['deadline']))}" if c["deadline"] else "")
    return [f"{_name(db, c['swimmer_id'])}: {c['text'] or race}{when}", race if c["text"] and race else "",
            "It goes on their page, the Season Planner and their athlete plan."]


def _a_goal(c, db):
    from backend.routers.goals import GoalIn, create_goal
    create_goal(GoalIn(
        swimmer_id=c["swimmer_id"], text=c["text"], event=c["event"],
        target_time_seconds=c["target_time_seconds"], course=c["course"], meet_id=c["meet_id"],
        deadline=date.fromisoformat(c["deadline"]) if c["deadline"] else None,
    ), db)
    return f"Goal added for {_name(db, c['swimmer_id'])}."


# ---------------------------------------------------------------------------
# A new swimmer joining the squad, and observations on the swimmer's page
# ---------------------------------------------------------------------------

def _v_add_swimmer(p, db):
    from backend.services.staff_tools import match_swimmers
    name = " ".join(str(_text(p.get("name"), "Name", limit=80)).split())
    if len(name) < 2:
        raise ActionError("Name is missing")
    from sqlalchemy import func
    same = db.query(models.Swimmer).filter(func.lower(models.Swimmer.name) == name.lower()).first()
    if same:
        if same.active:
            raise ActionError(f"{same.name} is already in the squad (swimmer id {same.id})")
        raise ActionError(f"{same.name} is already on the list but not active - "
                          "turn them back on from their page instead")
    gender = str(p.get("gender") or "").strip().upper()[:1] or None
    if gender not in (None, "M", "F"):
        gender = None
    dob = _date(p.get("dob"), "Date of birth", required=False)
    if dob and not (date(1940, 1, 1) <= dob <= date.today()):
        raise ActionError("That date of birth doesn't look right")
    group = None
    if p.get("group_id") not in (None, "", "null"):
        gid = _int(p.get("group_id"), "Group")
        group = db.query(models.TrainingGroup).filter(
            models.TrainingGroup.id == gid, models.TrainingGroup.active.is_(True)).first()
        if not group:
            raise ActionError(f"There is no training group with id {gid}")
    squad = (group.squad if group and group.squad else None) or _text(p.get("squad"), "Squad", required=False, limit=60)
    if not squad:
        squads = {row[0] for row in db.query(models.Swimmer.squad).filter(
            models.Swimmer.active.is_(True), models.Swimmer.squad.isnot(None)).distinct()}
        squad = next(iter(squads)) if len(squads) == 1 else None
    # Names close to this one, so the card can ask "not Sam Jones?" before a duplicate is made.
    close = [s.name for s in match_swimmers(name, db, limit=3)
             if s.name.lower() != name.lower()]
    return {"name": name, "dob": dob.isoformat() if dob else None, "gender": gender, "squad": squad,
            "group_id": group.id if group else None, "group_name": group.name if group else None,
            "notes": _text(p.get("notes"), "Notes", required=False, limit=1000), "close": close}


def _d_add_swimmer(c, db):
    bits = [x for x in (
        f"born {_fmt(date.fromisoformat(c['dob']))}" if c["dob"] else None,
        {"M": "male", "F": "female"}.get(c["gender"] or ""),
        c["squad"],
        f"in {c['group_name']}" if c["group_name"] else "no training group yet",
    ) if x]
    return [f"New swimmer: {c['name']}" + (f" ({', '.join(bits)})" if bits else ""),
            c["notes"] or "",
            (f"Check it isn't {' or '.join(c['close'])}, already in the squad." if c["close"] else ""),
            "Their profile interview can be done from their page."]


def _a_add_swimmer(c, db):
    from backend.routers.swimmers import SwimmerCreate, create_swimmer
    from backend.services import groups as gs
    made = create_swimmer(SwimmerCreate(
        name=c["name"], dob=date.fromisoformat(c["dob"]) if c["dob"] else None,
        gender=c["gender"], squad=c["squad"], profile_notes=c["notes"],
    ), db)
    if c["group_id"]:
        gs.move(db, made["id"], c["group_id"], date.today(), "Joined the squad")
        db.commit()
    where = f" in {c['group_name']}" if c["group_name"] else ""
    return f"{c['name']} is added to the squad{where}."


OBS_TYPES = ("race", "aerobic", "threshold", "vo2", "speed", "recovery", "physical", "general")


def _v_observation(p, db):
    swimmer = _swimmer(db, p.get("swimmer_id"))
    kind = str(p.get("obs_type") or "").strip().lower()
    when = _date(p.get("date"), "Date", required=False) or date.today()
    if when > date.today():
        raise ActionError("An observation can't be dated in the future")
    return {"swimmer_id": swimmer.id, "obs_type": kind if kind in OBS_TYPES else "general",
            "date": when.isoformat(), "event": _text(p.get("event"), "Event", required=False, limit=40),
            "content": _text(p.get("content"), "What was seen", limit=2000)}


def _d_observation(c, db):
    about = c["obs_type"] + (f", {c['event']}" if c["event"] else "")
    return [f"{_name(db, c['swimmer_id'])} - {about}, {_fmt(date.fromisoformat(c['date']))}", c["content"],
            "It goes on the Observations tab of their page."]


def _a_observation(c, db):
    from backend.routers.swimmers import ObservationCreate, add_observation
    add_observation(c["swimmer_id"], ObservationCreate(
        obs_type=c["obs_type"], date=date.fromisoformat(c["date"]), event=c["event"], content=c["content"],
    ), db)
    return f"Observation added for {_name(db, c['swimmer_id'])}."


# ---------------------------------------------------------------------------
# Session Writer: the Session Builder
# ---------------------------------------------------------------------------

def _session(db: DBSession, session_id) -> models.Session:
    sid = _int(session_id, "Session")
    session = db.get(models.Session, sid)
    if not session:
        raise ActionError(f"There is no session with id {sid}")
    if session.status == "cancelled":
        raise ActionError(f"The session on {_fmt(session.date)} is cancelled")
    return session


def _session_label(session: models.Session) -> str:
    when = session.date.strftime("%a %d %b") if session.date else ""
    time = f" {session.start_time}" if session.start_time else ""
    return f"{when}{time}" + (f" ({session.squad})" if session.squad else "")


def _has_sets(builder: dict) -> bool:
    return any((b.get("items") or []) for b in builder.get("blocks") or [])


def _v_write_session(p, db):
    from backend.services import session_notation as N
    session = _session(db, p.get("session_id"))
    blocks = []
    for raw in (p.get("blocks") or [])[:12]:
        if not isinstance(raw, dict):
            continue
        if raw.get("kind") == "notes":
            blocks.append(dict(raw))
        elif raw.get("items"):
            blocks.append({**N.new_block(str(raw.get("name") or "Block"), raw.get("groups") or []),
                           **{k: raw[k] for k in ("id", "name", "groups", "items") if k in raw}})
        elif raw.get("text"):
            block = N.new_block(str(raw.get("name") or "Block"))
            block["items"] = N.parse_text(str(raw["text"]))
            blocks.append(block)
    if not any(b.get("items") for b in blocks):
        raise ActionError("There are no sets in the draft")
    return {"session_id": session.id, "title": _text(p.get("title"), "Title", required=False, limit=120) or "",
            "aims": [str(a)[:200] for a in (p.get("aims") or []) if str(a).strip()][:2], "blocks": blocks}


def _d_write_session(c, db):
    from backend.services import session_builder as B, session_notation as N
    session = db.get(models.Session, c["session_id"])
    current = B.builder_for(db, session)
    lines = [f"Write into {_session_label(session)}" + (f": {c['title']}" if c["title"] else "")]
    if _has_sets(current):
        lines.append("This replaces what is written there now.")
    text = N.session_text({"blocks": c["blocks"], "aims": c["aims"]}, current.get("effSys") or N.DEFAULT_SYS)
    lines += [line for line in text.splitlines()[1:] if line.strip()][:40]
    return lines


def _a_write_session(c, db):
    from backend.services import session_builder as B
    session = _session(db, c["session_id"])
    current = B.builder_for(db, session)
    current["blocks"] = c["blocks"]
    if c["title"]:
        current["title"] = c["title"]
    if c["aims"]:
        current["aims"] = (c["aims"] + ["", ""])[:2]
    B.apply_builder(db, session, current)
    db.commit()
    return f"Written into {_session_label(session)}. Open it to check and mark it ready."


def _h_write_session(c, proposer, db):
    session = db.get(models.Session, c["session_id"])
    return ("physiologist", f"Jess wrote the session for {_session_label(session)} and the coach kept it. "
                            "Anything in it for the swimmers expected that you would flag?")


def pending_draft(db, session_id: int) -> Optional[dict]:
    """The newest unticked "write it in" card for a session: what's on it."""
    rows = db.query(models.StaffNote).filter(models.StaffNote.action_status == "proposed") \
        .order_by(models.StaffNote.id.desc()).limit(100).all()
    for note in rows:
        action = note.proposed_action or {}
        payload = action.get("payload") or {}
        if action.get("type") == "write_session" and payload.get("session_id") == session_id:
            return payload
    return None


def _v_move_session(p, db):
    from datetime import date as Date
    from backend.services import session_moves as M
    session = db.get(models.Session, p.get("session_id")) if isinstance(p.get("session_id"), int) else None
    if not session:
        raise ActionError("Say which session is moving (its id)")
    try:
        day = Date.fromisoformat(str(p.get("date") or session.date.isoformat()))
    except ValueError:
        raise ActionError("The date must be YYYY-MM-DD")
    slot_id = p.get("pool_slot_id")
    if not slot_id:
        wanted = str(p.get("start_time") or "")[:5]
        slots = [s for s in db.query(models.PoolSlot).filter(models.PoolSlot.active.is_(True),
                                                             models.PoolSlot.day_of_week == day.weekday()).all()
                 if wanted and (s.time or "").startswith(wanted[:2])]
        if len(slots) != 1:
            options = db.query(models.PoolSlot).filter(models.PoolSlot.active.is_(True),
                                                       models.PoolSlot.day_of_week == day.weekday()).all()
            raise ActionError("Say which timetable session it goes to. That day has: " + (", ".join(
                f"pool_slot_id {s.id} at {s.time} ({s.squad or s.label or 'no squad'})" for s in options) or "none"))
        slot_id = slots[0].id
    move = {"session_id": session.id, "from_date": session.date, "from_slot_id": session.pool_slot_id,
            "date": day, "pool_slot_id": slot_id}
    try:
        steps = M.resolve(db, [move])
    except M.MoveError as e:
        raise ActionError(str(e))
    if not steps:
        raise ActionError("It is already on that session")
    reviewed = M.describe(steps)
    if p.get("reviewed") is not None and p["reviewed"] != reviewed:
        raise ActionError("Something changed since this was put up - ask again")
    return {"session_id": session.id, "date": day.isoformat(), "pool_slot_id": slot_id, "reviewed": reviewed}


def _d_move_session(c, db):
    lines = []
    for step in c["reviewed"]:
        lines.append(f"{'Swap back' if step['swapped'] else 'Move'} \"{step['title']}\" from {step['from']} to {step['to']}")
        lines += step["warnings"]
    return lines


def _a_move_session(c, db):
    from datetime import date as Date
    from backend.services import session_moves as M
    session = db.get(models.Session, c["session_id"])
    steps = M.resolve(db, [{"session_id": session.id, "from_date": session.date, "from_slot_id": session.pool_slot_id,
                            "date": Date.fromisoformat(c["date"]), "pool_slot_id": c["pool_slot_id"]}])
    said = "; ".join(f"\"{s['title']}\" is now on {s['to']}" for s in M.describe(steps))
    M.apply(db, steps)
    return said + "."


def move_back(action: dict, db) -> Optional[dict]:
    """What it takes to undo a move, worked out before it is made. None when
    moving back would not put things as they were (a register or notes are
    involved, or it left the timetable), so no Undo is offered."""
    from backend.services import session_moves as M
    reviewed = (action.get("payload") or {}).get("reviewed") or []
    session = db.get(models.Session, (action.get("payload") or {}).get("session_id"))
    if not session or any(s["happened"] or s["warnings"] for s in reviewed) or not M.on_timetable(session):
        return None
    return {"date": session.date.isoformat(), "pool_slot_id": session.pool_slot_id}


def moved_to(action: dict, db) -> Optional[models.Session]:
    """The session a moved plan is on now."""
    payload = action.get("payload") or {}
    rows = db.query(models.Session).filter(models.Session.date == date.fromisoformat(payload["date"]),
                                           models.Session.pool_slot_id == payload["pool_slot_id"]).all()
    from backend.services import session_moves as M
    written = [s for s in rows if M.is_written(s)]
    return written[0] if written else None


# ---------------------------------------------------------------------------
# How much checking a change needs. Fixed here, not left to the model: it can
# ask for a tick, never skip one.
# ---------------------------------------------------------------------------

def runs_at_once(action: dict, db) -> bool:
    """Small, easily undone changes the coach asked for, which need no tick.
    Everything else waits on its card."""
    from backend.services import session_builder as B
    kind, payload = action.get("type"), action.get("payload") or {}
    if kind == "mark_ready":
        session = db.get(models.Session, payload.get("session_id"))
        return bool(session) and _has_sets(B.builder_for(db, session))
    if kind in ("add_coaching_note", "add_observation"):
        return True
    if kind == "move_session":
        reviewed = payload.get("reviewed") or []
        return len(reviewed) == 1 and move_back(action, db) is not None
    return False


def _v_mark_ready(p, db):
    from backend.services import session_builder as B
    session = _session(db, p.get("session_id"))
    # A session waiting on its "write it in" card can be readied with it: the
    # cards are ticked in order, and this is checked again then.
    if not _has_sets(B.builder_for(db, session)) and not pending_draft(db, session.id):
        raise ActionError(f"Nothing is written for {_session_label(session)} yet")
    return {"session_id": session.id}


def _d_mark_ready(c, db):
    return [f"Mark {_session_label(db.get(models.Session, c['session_id']))} as Ready",
            "It shows on Home as ready to run."]


def _a_mark_ready(c, db):
    from datetime import datetime, timezone
    from backend.services import session_builder as B
    session = _session(db, c["session_id"])
    if not _has_sets(B.builder_for(db, session)):
        raise ActionError(f"Nothing is written for {_session_label(session)} yet - write it in first")
    session.plan_ready_at = session.plan_ready_at or datetime.now(timezone.utc)
    from backend.services import style_learning
    style_learning.queue_learning(db, session)
    db.commit()
    return f"{_session_label(session)} is marked ready."


def _v_record_attendance(p, db):
    session = _session(db, p.get("session_id"))
    absent = []
    for item in (p.get("absent") or [])[:40]:
        if isinstance(item, int):
            item = {"swimmer_id": item}
        if not isinstance(item, dict):
            continue
        swimmer = _swimmer(db, item.get("swimmer_id"))
        absent.append({"swimmer_id": swimmer.id,
                       "reason": _text(item.get("reason"), "Reason", required=False, limit=200)})
    present = [_swimmer(db, sid).id for sid in (p.get("present") or [])[:60]]
    if not absent and not present and not p.get("everyone_else_present"):
        raise ActionError("Say who was off (or who was in)")
    clash = {a["swimmer_id"] for a in absent} & set(present)
    if clash:
        raise ActionError(f"{_name(db, next(iter(clash)))} is down as both in and off")
    return {"session_id": session.id, "absent": absent, "present": present,
            "everyone_else_present": bool(p.get("everyone_else_present"))}


def _everyone_else(db: DBSession, c: dict) -> list:
    """Swimmers usually at this slot, not already on the register, not away,
    and not named either way - who 'everyone else was in' means."""
    from backend.routers.sessions import get_register
    named = {a["swimmer_id"] for a in c["absent"]} | set(c["present"])
    return [row for row in get_register(c["session_id"], db)
            if row["usual_for_slot"] and row["attended"] is None and not row["exception_reason"]
            and row["swimmer_id"] not in named]


def _d_record_attendance(c, db):
    session = db.get(models.Session, c["session_id"])
    lines = [f"Register for {_session_label(session)}"]
    if c["absent"]:
        lines.append("Off: " + "; ".join(
            _name(db, a["swimmer_id"]) + (f" ({a['reason']})" if a["reason"] else "") for a in c["absent"]))
    if c["present"]:
        lines.append("In: " + ", ".join(_name(db, sid) for sid in c["present"]))
    if c["everyone_else_present"]:
        others = _everyone_else(db, c)
        lines.append(f"Everyone else usually there is marked in ({len(others)})"
                     + (": " + ", ".join(r["swimmer_name"] for r in others[:20]) if others else ""))
    lines.append("Groups and how they went can still be filled in on the register.")
    return lines


def _a_record_attendance(c, db):
    from backend.routers.sessions import RegisterEntry, RegisterSubmit, submit_register
    session = _session(db, c["session_id"])
    existing = {e.swimmer_id: e for e in db.query(models.SessionEntry).filter(
        models.SessionEntry.session_id == session.id).all()}

    def entry(swimmer_id, attended, note=None):
        old = existing.get(swimmer_id)
        return RegisterEntry(
            swimmer_id=swimmer_id, attended=attended,
            group_planned=old.group_planned if old else None, sub_group_planned=old.sub_group_planned if old else None,
            group_done=old.group_done if old and attended else None,
            sub_group_done=old.sub_group_done if old and attended else None,
            coach_observation=note if note is not None else (old.coach_observation if old else None),
            response=old.response if old and attended else None,
        )

    entries = [entry(a["swimmer_id"], False, a["reason"]) for a in c["absent"]]
    entries += [entry(sid, True) for sid in c["present"]]
    if c["everyone_else_present"]:
        entries += [entry(row["swimmer_id"], True) for row in _everyone_else(db, c)]
    status = session.status
    submit_register(session.id, RegisterSubmit(entries=entries, run_ai=False, session_complete=False), db)
    if status == "completed":
        session.status = status
    db.commit()
    off = len(c["absent"])
    return (f"Register saved for {_session_label(session)}: {len(entries) - off} in, {off} off."
            " Groups and how they went can be added on the register.")


def _h_record_attendance(c, proposer, db):
    unwell = [a for a in c["absent"] if re.search(r"\b(ill|sick|unwell|injur|hurt|pain|virus|flu|covid)", (a["reason"] or "").lower())]
    if not unwell:
        return None
    names = ", ".join(_name(db, a["swimmer_id"]) + f" ({a['reason']})" for a in unwell)
    return ("physiologist", f"Off unwell or hurt at {_session_label(db.get(models.Session, c['session_id']))}: "
                            f"{names}. Anything to note for their training?")


def _week_to_copy(db: DBSession, week_start: date, squad: Optional[str]) -> tuple:
    from backend.services import session_builder as B
    monday = week_start - timedelta(days=week_start.weekday())
    q = db.query(models.Session).filter(
        models.Session.date >= monday, models.Session.date <= monday + timedelta(days=6),
        models.Session.status != "cancelled",
    )
    if squad:
        q = q.filter(models.Session.squad == squad)
    copy, skip = [], []
    for session in q.order_by(models.Session.date, models.Session.start_time).all():
        if not _has_sets(B.builder_for(db, session)):
            continue
        nxt = session.date + timedelta(days=7)
        taken = db.query(models.Session).filter(
            models.Session.date == nxt, models.Session.status != "cancelled",
            (models.Session.pool_slot_id == session.pool_slot_id) if session.pool_slot_id
            else (models.Session.start_time == session.start_time),
        ).first()
        (skip if taken else copy).append(session)
    return monday, copy, skip


def _v_copy_week(p, db):
    week = _date(p.get("week_start"), "Week")
    squad = _text(p.get("squad"), "Squad", required=False, limit=60)
    monday, copy, skip = _week_to_copy(db, week, squad)
    if not copy:
        why = " (each already has a session the week after)" if skip else ""
        raise ActionError(f"There are no written sessions to copy in the week of {_fmt(monday)}{why}")
    return {"week_start": monday.isoformat(), "squad": squad, "session_ids": [s.id for s in copy],
            "skipped_ids": [s.id for s in skip]}


def _d_copy_week(c, db):
    lines = [f"Copy the week of {_fmt(date.fromisoformat(c['week_start']))} into the next week:"]
    lines += [f"{_session_label(db.get(models.Session, sid))}" for sid in c["session_ids"]]
    if c["skipped_ids"]:
        lines.append("Left alone (next week already has one): "
                     + ", ".join(_session_label(db.get(models.Session, sid)) for sid in c["skipped_ids"]))
    return lines


def _a_copy_week(c, db):
    from backend.services import session_builder as B
    _, copy, _ = _week_to_copy(db, date.fromisoformat(c["week_start"]), c["squad"])
    wanted = set(c["session_ids"])
    done = 0
    for session in copy:
        if session.id in wanted:
            B.copy_to_next_week(db, session)
            done += 1
    db.commit()
    return f"Copied {done} session{'s' if done != 1 else ''} into next week."


# ---------------------------------------------------------------------------
# The registry
# ---------------------------------------------------------------------------

ACTIONS = {spec.type: spec for spec in [
    ActionSpec("create_meet", ("meets",), "Add this meet",
               '{"type": "create_meet", "name": "...", "start_date": "YYYY-MM-DD", "end_date": "YYYY-MM-DD or null", '
               '"location": "...", "course": "SCM|LCM", "level": "club|county|regional|national|international", "licence_level": "1|2|3|4 or null"}',
               _v_create_meet, _d_create_meet, _a_create_meet, _h_create_meet),
    ActionSpec("add_entries", ("meets",), "Enter these swims",
               '{"type": "add_entries", "meet_id": 3, "entries": [{"swimmer_id": 12, "event": "100 Freestyle", "priority": "A|B|C"}]}',
               _v_add_entries, _d_add_entries, _a_add_entries, _h_add_entries),
    ActionSpec("record_results", ("meets",), "Record these results",
               '{"type": "record_results", "meet_id": 3, "results": [{"swimmer_id": 12, "event": "100 Freestyle", "time": "1:02.45", "round": "Heat|Final|null"}]}',
               _v_record_results, _d_record_results, _a_record_results, _h_record_results),
    ActionSpec("log_load_event", ("physiologist", "manager"), "Log this",
               '{"type": "log_load_event", "swimmer_id": 12, "event_type": "illness|injury|travel|camp|extra_load|other", '
               '"date_from": "YYYY-MM-DD", "date_to": "YYYY-MM-DD or null", "severity": 1-3, "description": "...", "resolved": false}',
               _v_log_load_event, _d_log_load_event, _a_log_load_event, _h_log_load_event),
    ActionSpec("update_load_event", ("physiologist", "manager"), "Update the log",
               '{"type": "update_load_event", "event_id": 42, "description": "... or omit", "severity": "1-3 or omit", '
               '"date_from": "YYYY-MM-DD or omit", "date_to": "YYYY-MM-DD, null, or omit", "resolved": "true/false or omit", '
               '"merge_event_ids": [43]}',
               _v_update_load_event, _d_update_load_event, _a_update_load_event, _h_update_load_event),
    ActionSpec("adjust_week_load", ("physiologist", "planner"), "Change the load",
               '{"type": "adjust_week_load", "macro_id": 5, "pathway_id": null, "weeks": [{"week_start": "YYYY-MM-DD", "overall": 0-100, "note": "..."}]}',
               _v_adjust_week_load, _d_adjust_week_load, _a_adjust_week_load, _h_adjust_week_load),
    ActionSpec("add_block", ("planner",), "Add this block",
               '{"type": "add_block", "macro_id": 5, "name": "...", "phase_type": "base|build|peak|taper|competition|recovery|transition", '
               '"date_from": "YYYY-MM-DD", "date_to": "YYYY-MM-DD", "notes": "..."}',
               _v_add_block, _d_add_block, _a_add_block, _h_add_block),
    ActionSpec("move_pathway", ("planner", "manager"), "Move them",
               '{"type": "move_pathway", "swimmer_id": 12, "to_pathway_id": 4, "qualification_status": "qualified|close|not_qualified|unknown", "date_from": "YYYY-MM-DD or null for today", "reason": "..."}',
               _v_move_pathway, _d_move_pathway, _a_move_pathway, _h_move_pathway),
    ActionSpec("set_qualification", ("analyst",), "Update qualification",
               '{"type": "set_qualification", "swimmer_id": 12, "pathway_id": 4, "status": "qualified|close|not_qualified|unknown", "reason": "..."}',
               _v_qualification, _d_qualification, _a_qualification, _h_qualification),
    ActionSpec("set_time_target", ("analyst",), "Set this target",
               '{"type": "set_time_target", "swimmer_id": 12, "label": "...", "distance": 100, "stroke": "free", '
               '"target_time": "1:01.50", "deadline": "YYYY-MM-DD or null", "reason": "..."}',
               _v_time_target, _d_time_target, _a_time_target, _no_handoff),
    ActionSpec("set_meet_target_times", ("analyst",), "Set these target times",
               '{"type": "set_meet_target_times", "meet_id": 3, "swimmer_id": 12, "target_times": {"100 Freestyle": "1:01.50"}}',
               _v_meet_target_times, _d_meet_target_times, _a_meet_target_times, _no_handoff),
    ActionSpec("set_status", ("manager",), "Change status",
               '{"type": "set_status", "swimmer_id": 12, "status": "active|injury|sabbatical", "reason": "..."}',
               _v_set_status, _d_set_status, _a_set_status, _h_set_status),
    ActionSpec("add_availability", ("manager",), "Add to availability",
               '{"type": "add_availability", "swimmer_id": 12, "reason": "holiday|exams|work|injury|other", '
               '"date_from": "YYYY-MM-DD", "date_to": "YYYY-MM-DD", "notes": "..."}',
               _v_add_availability, _d_add_availability, _a_add_availability, _h_add_availability),
    ActionSpec("move_group", ("manager",), "Move them",
               '{"type": "move_group", "swimmer_id": 12, "group_id": 3, "date_from": "YYYY-MM-DD", "reason": "..."}',
               _v_move_group, _d_move_group, _a_move_group, _h_move_group),
    ActionSpec("set_usual_session", ("manager",), "Change their usual sessions",
               '{"type": "set_usual_session", "swimmer_id": 12, "slot_id": 4, "attend": true, "reason": "..."}',
               _v_usual_session, _d_usual_session, _a_usual_session, _no_handoff),
    ActionSpec("add_coaching_note", ("manager",), "Add this note",
               '{"type": "add_coaching_note", "title": "...", "body": "...", "swimmer_ids": [12], '
               '"date_from": "YYYY-MM-DD", "date_to": "YYYY-MM-DD"}',
               _v_coaching_note, _d_coaching_note, _a_coaching_note, _no_handoff),
    ActionSpec("withdraw_entries", ("meets",), "Take these out",
               '{"type": "withdraw_entries", "meet_id": 3, "entries": [{"swimmer_id": 12, "event": "200 Butterfly"}]} '
               '- to change a swim, withdraw the old one and add_entries the new one',
               _v_withdraw_entries, _d_withdraw_entries, _a_withdraw_entries, _no_handoff),
    ActionSpec("add_right_now_note", ("physiologist", "manager"), "Note this",
               '{"type": "add_right_now_note", "swimmer_id": 12, "kind": "injury|illness|other", "title": "Left shoulder", '
               '"detail": "...", "impact": "what it means for training", "date_from": "YYYY-MM-DD or null for today", '
               '"until": "YYYY-MM-DD or null until cleared"} - an injury, illness or anything that holds now; '
               'it shows on the Session Builder',
               _v_right_now_note, _d_right_now_note, _a_right_now_note, _h_right_now_note),
    ActionSpec("clear_right_now_note", ("physiologist", "manager"), "Clear it",
               '{"type": "clear_right_now_note", "note_id": 7, "why": "back training fully"}',
               _v_clear_right_now_note, _d_clear_right_now_note, _a_clear_right_now_note, _no_handoff),
    ActionSpec("set_goal", ("analyst", "manager"), "Add this goal",
               '{"type": "set_goal", "swimmer_id": 12, "text": "the goal in words", "event": "100 Free or null", '
               '"target_time": "1:01.50 or null", "course": "SC|LC|null", "meet_id": "3 or null", "deadline": "YYYY-MM-DD or null"}',
               _v_goal, _d_goal, _a_goal, _no_handoff),
    ActionSpec("add_swimmer", ("manager",), "Add them to the squad",
               '{"type": "add_swimmer", "name": "First Last", "dob": "YYYY-MM-DD or null", "gender": "M|F|null", '
               '"squad": "Silver 1 or null", "group_id": "3 or null", "notes": "anything the coach said about them, or null"} '
               '- a new swimmer joining. Look them up with find_swimmer first: if they are already there, '
               'do not add them again',
               _v_add_swimmer, _d_add_swimmer, _a_add_swimmer, _no_handoff),
    ActionSpec("add_observation", ("manager", "physiologist", "analyst"), "Add this observation",
               '{"type": "add_observation", "swimmer_id": 12, "obs_type": "' + "|".join(OBS_TYPES) + '", '
               '"content": "what was seen, in the coach\'s words", "date": "YYYY-MM-DD or null for today", '
               '"event": "100 Freestyle or null"} - something the coach noticed about a swimmer, for their '
               'record (not an injury or illness that holds now: that is add_right_now_note)',
               _v_observation, _d_observation, _a_observation, _no_handoff),
    ActionSpec("write_session", ("sessions",), "Write it in",
               '{"type": "write_session", "session_id": 40, "title": "...", "aims": ["..."], '
               '"blocks": [{"name": "Warm up", "text": "400 Free easy\\n4x50 Kick @1:00"}]}',
               _v_write_session, _d_write_session, _a_write_session, _h_write_session),
    ActionSpec("move_session", ("sessions",), "Move it",
               '{"type": "move_session", "session_id": 40, "date": "YYYY-MM-DD (omit if the same day)", '
               '"pool_slot_id": 3} or "start_time": "06:00" in place of pool_slot_id - moves a written plan to '
               'another timetable session, for one saved to the wrong one',
               _v_move_session, _d_move_session, _a_move_session, _no_handoff),
    ActionSpec("mark_ready", ("sessions",), "Mark it ready",
               '{"type": "mark_ready", "session_id": 40}',
               _v_mark_ready, _d_mark_ready, _a_mark_ready, _no_handoff),
    ActionSpec("record_attendance", ("manager",), "Save the register",
               '{"type": "record_attendance", "session_id": 40, "absent": [{"swimmer_id": 12, "reason": "ill"}], '
               '"present": [14], "everyone_else_present": true} - who was off (and in) at a session; '
               'everyone_else_present marks the rest of the usual swimmers in, when the coach says so',
               _v_record_attendance, _d_record_attendance, _a_record_attendance, _h_record_attendance),
    ActionSpec("copy_week", ("sessions",), "Copy them",
               '{"type": "copy_week", "week_start": "YYYY-MM-DD", "squad": "Silver 1 or null"}',
               _v_copy_week, _d_copy_week, _a_copy_week, _no_handoff),
]}


def actions_for(role: str) -> list:
    return [spec for spec in ACTIONS.values() if role in spec.roles]


def proposal_key(prepared: Optional[dict]) -> Optional[tuple]:
    """What a card is about, so a newer card for the same thing replaces the
    older one instead of standing beside it. None for actions where two cards
    can both be right (two results, two entries)."""
    if not isinstance(prepared, dict):
        return None
    payload = prepared.get("payload") or {}
    kind = prepared.get("type")
    if kind == "log_load_event":
        return (kind, payload.get("swimmer_id"), payload.get("event_type"))
    if kind == "update_load_event":
        return (kind, payload.get("event_id"))
    if kind == "set_status":
        return (kind, payload.get("swimmer_id"))
    if kind == "add_right_now_note":
        return (kind, payload.get("swimmer_id"), str(payload.get("title") or "").lower())
    if kind == "clear_right_now_note":
        return (kind, payload.get("note_id"))
    if kind == "add_swimmer":
        return (kind, str(payload.get("name") or "").lower())
    if kind in ("write_session", "mark_ready", "record_attendance", "move_session"):
        return (kind, payload.get("session_id"))
    return None


def prompt_block(role: str) -> str:
    """The actions a specialist may propose, as they are told about them."""
    specs = actions_for(role)
    if not specs:
        return ""
    lines = [
        "ACTIONS YOU CAN PROPOSE (the coach approves before anything changes):",
        *[f"- {spec.type}: {spec.schema}" for spec in specs],
        "Propose one only when the coach asked for it, or when it clearly follows from what you",
        "are saying. Use only ids that appear in your data. Otherwise set proposed_action to null.",
        "If you say you will do something, put it in proposed_action - the coach can only",
        "approve what you actually propose. Do the thing that was asked; do not substitute a",
        "different preparatory step for it.",
        "When the coach tells you something to record - a result, a date, an illness - propose",
        "recording it straight away. Never ask them to repeat what they already said; ask only",
        "about what is genuinely missing, and still propose what you can.",
        "Check the briefing first. If it is already ON THEIR RECORD, do not log it again: change",
        "that log instead. If a card for it is already WAITING FOR THE COACH, propose again only",
        "when the coach has added something; your new card replaces the old one.",
    ]
    if "update_load_event" in {spec.type for spec in specs}:
        lines += [
            "To correct or add to a log on the record, propose update_load_event with its log id and",
            "only the fields that change. Where the same thing is logged twice, keep one and put the",
            "others in merge_event_ids - you cannot merge or tidy logs any other way, so never say",
            "you will without proposing it.",
        ]
    example = EXAMPLES.get(role)
    if example:
        lines += ["", "EXAMPLE", example]
    return "\n".join(lines)


# One worked example per role. The fast model follows an example far more
# reliably than a rule about when to act.
EXAMPLES = {
    "meets": (
        'Coach: "Ruby 1:02.45 in the 100 free heat and 31.20 in the 50 fly" (meet in focus id 8, Ruby is id 12)\n'
        '-> {"speak": true, "kind": "observation", "message": "Two results for Ruby at this meet.", '
        '"question_for_coach": null, "swimmer_ids": [12], "week_start": null, "ask_colleague": null, '
        '"proposed_action": {"type": "record_results", "meet_id": 8, "results": ['
        '{"swimmer_id": 12, "event": "100 Freestyle", "time": "1:02.45", "round": "Heat"}, '
        '{"swimmer_id": 12, "event": "50 Butterfly", "time": "31.20", "round": null}]}}'
    ),
    "manager": (
        'Coach: "Leo is off with glandular fever from Monday 5 Oct" (Leo is id 7)\n'
        '-> {"speak": true, "kind": "concern", "message": "Logging Leo\'s glandular fever - that is usually weeks, not days.", '
        '"question_for_coach": "Has a doctor given a return date?", "swimmer_ids": [7], "week_start": null, '
        '"ask_colleague": {"role": "physiologist", "question": "How should Leo\'s return be graded?"}, '
        '"proposed_action": {"type": "log_load_event", "swimmer_id": 7, "event_type": "illness", '
        '"date_from": "2026-10-05", "date_to": null, "severity": 3, "description": "Glandular fever", "resolved": false}}'
    ),
    "planner": (
        'Coach: "Drop week 3 of the build to 60, they are cooked"\n'
        '-> propose adjust_week_load for that week with overall 60 and a note, and say what it does to the shape.'
    ),
    "physiologist": (
        'Coach: "Maya has a stress reaction in her foot, 4 weeks no kicking"\n'
        '-> propose log_load_event (injury, severity 2, not resolved) and say what load she can still take.'
    ),
    "analyst": (
        'Coach: "Aim Sam at 58.9 for the 100 free by Regionals"\n'
        '-> propose set_time_target with that time and the Regionals date as deadline, and say whether '
        'the evidence supports it.'
    ),
}


def prepare(role: str, raw, db: DBSession) -> Optional[dict]:
    """Validate a proposed action for storage. Returns None if it cannot stand.

    The stored form keeps the cleaned payload plus the button label and a plain
    summary, so the page can show exactly what will happen before it happens.
    """
    if not isinstance(raw, dict):
        return None
    spec = ACTIONS.get(str(raw.get("type") or ""))
    if not spec or role not in spec.roles:
        return None
    try:
        clean = spec.validate(raw, db)
        lines = [line for line in spec.describe(clean, db) if line]
    except ActionError as exc:
        return {"type": spec.type, "invalid": str(exc)}
    except Exception:
        return None
    return {"type": spec.type, "label": spec.label, "summary": lines, "payload": clean}


def execute(action: dict, proposer: str, db: DBSession) -> tuple:
    """Carry out an approved action. Returns (result sentence, handoff or None).

    The payload is validated again first: the world may have moved on between
    the proposal and the approval - the meet added by hand, the swimmer moved.
    """
    spec = ACTIONS.get(action.get("type"))
    if not spec:
        raise ActionError("Unknown action")
    clean = spec.validate(action.get("payload") or {}, db)
    result = spec.apply(clean, db)
    handoff = None
    try:
        handoff = spec.handoff(clean, proposer, db)
    except Exception:
        handoff = None
    return result, handoff
