"""Tables the app puts under a staff reply, built straight from its data.

A member of staff calls show(...); the coach sees the table exactly as the app
holds it, and the model gets a short summary to comment on - it never re-types
the list, so it cannot get a day, a time or a name wrong in it.

A panel: {"kind", "title", "sections": [{"heading", "columns", "rows"}],
"notes": [...], "link": {"label", "to"} | None, "text": str (message panels)}.
"""
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import gala_tools, staff_tools


class PanelError(ValueError):
    pass


KINDS = {
    "gala_by_day": "A gala's schedule day by day: each session, our swimmers' races in event order, with event number, entry time and target.",
    "gala_by_swimmer": "A gala's schedule swimmer by swimmer (or for one swimmer): each race's day, session and event number.",
    "gala_results": "Results from a gala that has been swum, with PBs marked.",
    "gala_clashes": "Races at a gala too close together for one swimmer, and busy sessions.",
    "entry_check": "Against the gala's qualifying times: qualifies but not entered, entered without a qualifying time, needs a conversion.",
    "race_compare": "One swimmer's race (latest, or at a given gala) beside their PB, lap by lap.",
    "pbs": "One swimmer's PBs in both pools.",
    "attendance": "The squad's attendance from the registers, longest missing first.",
    "right_now": "Right-now notes (injuries, illness) and time away.",
    "sessions": "Sessions between two dates: written, ready, squad.",
    "round_up": "The week's round-up: galas coming and their loose ends, sessions to write or mark ready, registers not taken, right-now notes, the job list.",
    "message": "A message you have drafted for the coach to copy and send themselves (parents, a swimmer, the squad). Give title and text.",
}


def _meet(args: dict, db: DBSession) -> models.Meet:
    meet = db.get(models.Meet, int(args["meet_id"])) if args.get("meet_id") else None
    if not meet and args.get("meet"):
        found = staff_tools.match_meets(str(args["meet"]), db)
        meet = found[0] if len(found) == 1 else None
        if len(found) > 1:
            raise PanelError("Several galas match; give meet_id: " + ", ".join(f"{m.id} {m.name}" for m in found[:5]))
    if not meet:
        raise PanelError("Which gala? Give meet_id (from get_meet or list_meets).")
    return meet


def _swimmer(args: dict, db: DBSession, required: bool = False) -> Optional[models.Swimmer]:
    swimmer = db.get(models.Swimmer, int(args["swimmer_id"])) if args.get("swimmer_id") else None
    if not swimmer and args.get("swimmer"):
        found = staff_tools.match_swimmers(str(args["swimmer"]), db)
        if len(found) == 1:
            swimmer = found[0]
    if required and not swimmer:
        raise PanelError("Which swimmer? Give swimmer_id.")
    return swimmer


def _race_line(race: dict) -> str:
    parts = [race["event"]]
    if race.get("event_number"):
        parts.insert(0, f"Ev {race['event_number']}")
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Builders: each returns (panel, summary for the model)
# ---------------------------------------------------------------------------

def _gala_by_day(args, db):
    meet = _meet(args, db)
    swimmer = _swimmer(args, db)
    sheet = gala_tools.day_sheet(meet, db, swimmer.id if swimmer else None)
    sections, lines = [], []
    for day in sheet["days"]:
        rows = []
        for session in day["sessions"]:
            times = " · ".join(x for x in [f"warm-up {session['warm_up']}" if session["warm_up"] else "",
                                           f"start {session['start']}" if session["start"] else ""] if x)
            for race in session["races"]:
                rows.append([session["name"] + (f" ({times})" if times else ""), race.get("event_number") or "",
                             race["event"], race["swimmer"], race.get("entry_time") or "", race.get("target") or ""])
                lines.append(f"{day['day']} {session['name']}: {race['swimmer']} {_race_line(race)}")
            if not session["races"]:
                rows.append([session["name"] + (f" ({times})" if times else ""), "", "Nobody swimming", "", "", ""])
        sections.append({"heading": day["day"], "columns": ["Session", "Ev", "Event", "Swimmer", "Entry", "Target"],
                         "rows": rows})
    if sheet["not_on_timetable"]:
        sections.append({"heading": "Not on the timetable yet",
                         "columns": ["Swimmer", "Event", "Entry"],
                         "rows": [[r["swimmer"], r["event"], r.get("entry_time") or ""] for r in sheet["not_on_timetable"]]})
        lines += [f"NOT ON TIMETABLE: {r['swimmer']} {r['event']}" for r in sheet["not_on_timetable"]]
    notes = []
    if not sheet["has_timetable"]:
        notes.append("No timetable has been added to this gala yet.")
    who = f"{swimmer.name} at " if swimmer else ""
    panel = {"kind": "gala_by_day", "title": f"{who}{meet.name} - day by day",
             "sections": sections, "notes": notes,
             "link": {"label": "Open the day sheet", "to": f"/meets/{meet.id}/day-sheet"}}
    summary = f"{sheet['swimmer_count']} swimmers, {sheet['race_count']} races.\n" + "\n".join(lines[:80])
    return panel, summary


def _gala_by_swimmer(args, db):
    meet = _meet(args, db)
    swimmer = _swimmer(args, db)
    sheet = gala_tools.day_sheet(meet, db, swimmer.id if swimmer else None)
    per = {}
    for day in sheet["days"]:
        for session in day["sessions"]:
            for race in session["races"]:
                per.setdefault(race["swimmer"], []).append(
                    [day["day"], session["name"], race.get("event_number") or "", race["event"],
                     race.get("entry_time") or "", race.get("target") or ""])
    for race in sheet["not_on_timetable"]:
        per.setdefault(race["swimmer"], []).append(["Not on the timetable yet", "", "", race["event"],
                                                     race.get("entry_time") or "", race.get("target") or ""])
    sections = [{"heading": name, "columns": ["Day", "Session", "Ev", "Event", "Entry", "Target"], "rows": rows}
                for name, rows in sorted(per.items(), key=lambda kv: kv[0] or "")]
    notes = [] if sections else ["Nobody is entered" + (f" for {swimmer.name}" if swimmer else "") + "."]
    title = f"{swimmer.name} at {meet.name}" if swimmer else f"{meet.name} - who swims what"
    panel = {"kind": "gala_by_swimmer", "title": title, "sections": sections, "notes": notes,
             "link": {"label": "Open the gala", "to": f"/meets/{meet.id}"}}
    summary = "\n".join(f"{name}: " + "; ".join(f"{r[3]} {r[0]} {r[1]}".strip() for r in rows)
                        for name, rows in per.items()) or notes[0]
    return panel, summary


def _gala_results(args, db):
    meet = _meet(args, db)
    swimmer = _swimmer(args, db)
    data = staff_tools.meet_results(meet, db, swimmer.id if swimmer else None)
    rows = [[r["swimmer"], r["event"], r.get("round") or "", r["time"],
             "PB" if r.get("personal_best") else ""] for r in data.get("results", [])]
    sections = [{"heading": None, "columns": ["Swimmer", "Event", "Round", "Time", ""], "rows": rows}] if rows else []
    if data.get("relays"):
        sections.append({"heading": "Relays", "columns": ["Relay", "Team", "Time", "Swimmers"],
                         "rows": [[r["event"], r["team"], r["time"] or "", ", ".join(x for x in r["legs"] if x)]
                                  for r in data["relays"]]})
    pbs = sum(1 for r in data.get("results", []) if r.get("personal_best"))
    panel = {"kind": "gala_results", "title": f"{meet.name} - results" + (f" for {swimmer.name}" if swimmer else ""),
             "sections": sections, "notes": [] if rows else ["No results recorded for this gala yet."],
             "link": {"label": "Open the gala", "to": f"/meets/{meet.id}"}}
    summary = f"{len(rows)} swims, {pbs} PBs.\n" + "\n".join(" ".join(str(c) for c in r if c) for r in rows[:60])
    return panel, summary


def _gala_clashes(args, db):
    meet = _meet(args, db)
    swimmer = _swimmer(args, db)
    data = gala_tools.clashes(meet, db, swimmer.id if swimmer else None)
    rows = []
    for c in data["clashes"]:
        gap = "back to back" if c["back_to_back"] else f"{c['events_between']} events between"
        if c["minutes_between"] is not None:
            gap += f", {c['minutes_between']} min"
        first = (f"Ev {c['first_number']} " if c.get("first_number") else "") + c["first"]
        second = (f"Ev {c['second_number']} " if c.get("second_number") else "") + c["second"]
        rows.append([c["swimmer"], f"{c['day']} {c['session']}", first, second, gap])
    sections = [{"heading": "Tight turnarounds", "columns": ["Swimmer", "Session", "First", "Then", "Gap"],
                 "rows": rows}] if rows else []
    if data["busy_sessions"]:
        sections.append({"heading": "Busy sessions", "columns": ["Swimmer", "Session", "Races"],
                         "rows": [[b["swimmer"], f"{b['day']} {b['session']}", ", ".join(b["races"])]
                                  for b in data["busy_sessions"]]})
    notes = [data["rule"]]
    if not rows and not data["busy_sessions"]:
        notes.insert(0, "No clashes: nobody has two races close together.")
    if data["not_on_timetable"]:
        notes.append(f"{len(data['not_on_timetable'])} races are not on the timetable yet, so they could not be checked.")
    if not data["has_timetable"]:
        notes = ["No timetable has been added to this gala yet, so clashes cannot be checked."]
    panel = {"kind": "gala_clashes", "title": f"{meet.name} - clashes", "sections": sections, "notes": notes,
             "link": {"label": "Open the day sheet", "to": f"/meets/{meet.id}/day-sheet"}}
    summary = "\n".join(" | ".join(r) for r in rows) or notes[0]
    if data["busy_sessions"]:
        summary += "\nBusy: " + "; ".join(f"{b['swimmer']} {b['session']} ({len(b['races'])})" for b in data["busy_sessions"])
    return panel, summary


def _entry_check(args, db):
    meet = _meet(args, db)
    data = gala_tools.entry_check(meet, db)
    link = {"label": "Open the gala", "to": f"/meets/{meet.id}"}
    if not data["has_standards"]:
        return ({"kind": "entry_check", "title": f"{meet.name} - entry check", "sections": [],
                 "notes": [data["note"]], "link": link}, data["note"])

    def row(item):
        gap = f"+{item['gap']:.2f}s" if isinstance(item.get("gap"), (int, float)) and item["gap"] > 0 else ""
        return [item["swimmer"], item["event"], item.get("best") or "-", item.get("standard") or "-", gap]

    sections = []
    named = [("Qualifies, not entered", "qualifies_not_entered"),
             ("Needs a time converting", "needs_a_conversion"),
             ("Entered without a qualifying time on record", "entered_without_a_qualifying_time")]
    lines = []
    for heading, key in named:
        items = data[key]
        if items:
            sections.append({"heading": heading, "columns": ["Swimmer", "Event", "Best", "Standard", "Gap"],
                             "rows": [row(i) for i in items]})
            lines.append(f"{heading}: " + "; ".join(f"{i['swimmer']} {i['event']}" for i in items[:30]))
    notes = [] if sections else ["Everyone who qualifies is entered, and every entry has a qualifying time."]
    notes.append("Checked against: " + ", ".join(data["standards"]))
    panel = {"kind": "entry_check", "title": f"{meet.name} - entry check", "sections": sections,
             "notes": notes, "link": link}
    return panel, "\n".join(lines) or notes[0]


def _race_compare(args, db):
    swimmer = _swimmer(args, db, required=True)
    if not args.get("event"):
        raise PanelError("Which event? Give event, like '100 Back'.")
    data = gala_tools.race_compare(swimmer, str(args["event"]), db, args.get("course"), args.get("meet_id"))
    if data.get("error"):
        raise PanelError(data["error"])
    race, other = data["race"], data.get("compared_with")
    head = [["This race", race["time"], race.get("date") or "", race.get("meet") or "", race.get("round") or ""]]
    if other:
        head.append([data["compared_with_label"], other["time"], other.get("date") or "", other.get("meet") or "",
                     other.get("round") or ""])
    sections = [{"heading": None, "columns": ["", "Time", "Date", "Gala", "Round"], "rows": head}]
    if data.get("by_lap"):
        sections.append({"heading": "Lap by lap", "columns": ["Lap", "This race", data["compared_with_label"], "Difference"],
                         "rows": [[lap["to"] or str(lap["lap"]), f"{lap['race']:.2f}", f"{lap['compared']:.2f}",
                                   f"{lap['difference']:+.2f}"] for lap in data["by_lap"]]})
    notes = [n for n in [data.get("note")] if n]
    if data.get("difference") is not None:
        notes.insert(0, f"{data['difference']:+.2f}s against the {data['compared_with_label']}." +
                     (" A PB." if data["is_pb"] else ""))
    panel = {"kind": "race_compare", "title": f"{swimmer.name} - {data['event']} {data['course'] or ''}".strip(),
             "sections": sections, "notes": notes,
             "link": {"label": f"{swimmer.name}'s page", "to": f"/swimmers/{swimmer.id}"}}
    summary = "; ".join(notes)
    if data.get("by_lap"):
        summary += "\nLaps (this race vs compared, difference): " + ", ".join(
            f"{lap['to'] or lap['lap']}: {lap['race']:.2f} v {lap['compared']:.2f} ({lap['difference']:+.2f})"
            for lap in data["by_lap"])
    return panel, summary


def _pbs(args, db):
    from backend.services.goals import fmt_time
    from backend.services.target_times import SHORT_STROKE, personal_bests

    swimmer = _swimmer(args, db, required=True)
    times = db.query(models.SwimTime).filter(models.SwimTime.swimmer_id == swimmer.id).all()
    short, long_ = personal_bests(times, "SCM"), personal_bests(times, "LCM")
    stroke_order = ["Freestyle", "Backstroke", "Breaststroke", "Butterfly", "Individual Medley"]
    keys = sorted(set(short) | set(long_), key=lambda k: (stroke_order.index(k[1]) if k[1] in stroke_order else 9, k[0]))

    def cell(swim):
        return (fmt_time(swim.time_seconds), swim.date.strftime("%d %b %y") if swim.date else "") if swim else ("", "")

    rows = []
    for key in keys:
        s, l_ = cell(short.get(key)), cell(long_.get(key))
        rows.append([f"{key[0]} {SHORT_STROKE.get(key[1], key[1])}", s[0], s[1], l_[0], l_[1]])
    panel = {"kind": "pbs", "title": f"{swimmer.name} - PBs",
             "sections": [{"heading": None, "columns": ["Event", "Short course", "When", "Long course", "When"],
                           "rows": rows}] if rows else [],
             "notes": [] if rows else ["No times recorded yet."],
             "link": {"label": f"{swimmer.name}'s page", "to": f"/swimmers/{swimmer.id}"}}
    summary = "; ".join(f"{r[0]} SC {r[1] or '-'} LC {r[3] or '-'}" for r in rows) or "No times."
    return panel, summary


def _attendance(args, db):
    data = staff_tools._get_attendance(args, db)
    rows = [[s["swimmer"], f"{s['in']}/{s['registered']}" if s["registered"] else "-", s["last_in"],
             ", ".join(s["away"] or [])] for s in data["swimmers"]]
    panel = {"kind": "attendance", "title": f"Attendance - last {data['days']} days",
             "sections": [{"heading": None, "columns": ["Swimmer", "In / registered", "Last in", "Away"], "rows": rows}],
             "notes": [], "link": {"label": "Open the squad", "to": "/swimmers"}}
    summary = "\n".join(f"{r[0]}: {r[1]}, last in {r[2]}" + (f", away ({r[3]})" if r[3] else "") for r in rows[:40])
    return panel, summary


def _right_now(args, db):
    data = staff_tools._get_right_now(args, db)
    sections = []
    if data["right_now_notes"]:
        sections.append({"heading": "Right now", "columns": ["Swimmer", "What", "Since", "Until", "For training"],
                         "rows": [[n["swimmer"], f"{n['title']} ({n['kind']})", n["since"] or "", n["until"] or "",
                                   n.get("impact") or ""] for n in data["right_now_notes"]]})
    if data["time_away"]:
        sections.append({"heading": "Time away", "columns": ["Swimmer", "Why", "From", "To"],
                         "rows": [[a["swimmer"], a.get("reason") or "", a.get("from") or "", a.get("to") or ""]
                                  for a in data["time_away"]]})
    panel = {"kind": "right_now", "title": "Right now", "sections": sections,
             "notes": [data["note"]] if data.get("note") else [], "link": None}
    summary = "\n".join(" | ".join(str(c) for c in r if c) for s in sections for r in s["rows"]) or data.get("note") or ""
    return panel, summary


def _sessions(args, db):
    data = staff_tools._get_sessions(args, db)
    rows = []
    for s in data["sessions"]:
        state = "Cancelled" if s["status"] == "cancelled" else ("Ready" if s["ready"] else ("Written" if s["written"] else "Not written"))
        rows.append([s["day"], f"{s['start'] or ''}{'-' + s['end'] if s.get('end') else ''}", s.get("squad") or "",
                     s.get("title") or "", state])
    panel = {"kind": "sessions", "title": f"Sessions {data['from']}" + (f" to {data['to']}" if data["to"] != data["from"] else ""),
             "sections": [{"heading": None, "columns": ["Day", "Time", "Squad", "Title", ""], "rows": rows}] if rows else [],
             "notes": [] if rows else ["No sessions in the app for those dates."], "link": None}
    summary = "\n".join(" | ".join(c for c in r if c) for r in rows) or "No sessions."
    return panel, summary


def _round_up(args, db):
    from backend.services.jobs import round_up
    data = round_up(db)
    sections, lines = [], []
    if data["galas"]:
        rows = [[g["name"], g["date"], f"{g['swimmers']} swimmers, {g['races']} races",
                 "; ".join(g["loose_ends"]) or "All in order"] for g in data["galas"]]
        sections.append({"heading": "Galas coming up", "columns": ["Gala", "Starts", "Ours", "Loose ends"], "rows": rows})
        lines += [f"Gala {r[0]} {r[1]}: {r[3]}" for r in rows]
    for key, heading in (("sessions_to_write", "Sessions to write this week"),
                         ("sessions_to_mark_ready", "Written, not marked ready"),
                         ("registers_not_taken", "Registers not taken (last 7 days)")):
        if data[key]:
            sections.append({"heading": heading, "columns": ["When", "Squad"],
                             "rows": [[s["when"], s.get("squad") or ""] for s in data[key]]})
            lines.append(f"{heading}: " + ", ".join(s["when"] for s in data[key]))
    if data["right_now"]:
        sections.append({"heading": "Right now", "columns": ["Swimmer", "What"],
                         "rows": [[n["swimmer"], f"{n['title']} ({n['kind']})"] for n in data["right_now"]]})
        lines.append("Right now: " + ", ".join(f"{n['swimmer']} {n['title']}" for n in data["right_now"]))
    if data["jobs"]:
        sections.append({"heading": "The job list", "columns": ["Job", "Whose", "Due"],
                         "rows": [[j["title"], j["owner_label"], (j["due_label"] or "") + (" (late)" if j["overdue"] else "")]
                                  for j in data["jobs"]]})
        lines.append("Jobs: " + "; ".join(f"[{j['id']}] {j['title']} ({j['owner_label']})" for j in data["jobs"]))
    notes = []
    if data["cards_waiting"]:
        notes.append(f"{data['cards_waiting']} card{'s' if data['cards_waiting'] != 1 else ''} from the staff waiting for your tick.")
    if not sections:
        notes.insert(0, "Nothing outstanding this week.")
    panel = {"kind": "round_up", "title": f"This week - {data['today']}", "sections": sections, "notes": notes,
             "link": {"label": "Open Home", "to": "/"}}
    return panel, "\n".join(lines + notes)


def _message(args, db):
    text = str(args.get("text") or "").strip()
    if not text:
        raise PanelError("A message panel needs the text of the message.")
    title = str(args.get("title") or "Message to send")[:80]
    panel = {"kind": "message", "title": title, "sections": [], "notes": [], "link": None, "text": text[:4000]}
    return panel, "The draft is under your reply with a Copy button; nothing is sent."


_BUILDERS = {
    "gala_by_day": _gala_by_day, "gala_by_swimmer": _gala_by_swimmer, "gala_results": _gala_results,
    "gala_clashes": _gala_clashes, "entry_check": _entry_check, "race_compare": _race_compare,
    "pbs": _pbs, "attendance": _attendance, "right_now": _right_now, "sessions": _sessions,
    "message": _message, "round_up": _round_up,
}


def build(kind: str, args: dict, db: DBSession) -> tuple:
    """(panel, summary). Raises PanelError when it cannot be built as asked."""
    builder = _BUILDERS.get(kind)
    if not builder:
        raise PanelError(f"Unknown table; use one of {', '.join(KINDS)}")
    return builder(args or {}, db)


TOOL = {
    "name": "show",
    "description": (
        "Put a table from the app under your reply - the coach sees it exactly as the app holds it. "
        "Use it whenever the answer is a list of facts (a gala schedule, results, PBs, attendance, who is "
        "injured, sessions, clashes, the entry check, a race against a PB) and then DO NOT repeat the list: "
        "comment on it in a sentence or two (what stands out, what you would do). Kinds:\n"
        + "\n".join(f"- {k}: {v}" for k, v in KINDS.items())
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": list(KINDS)},
            "meet_id": {"type": "integer"}, "meet": {"type": "string"},
            "swimmer_id": {"type": "integer"}, "swimmer": {"type": "string"},
            "event": {"type": "string"}, "course": {"type": "string", "description": "SC or LC"},
            "date_from": {"type": "string"}, "date_to": {"type": "string"}, "squad": {"type": "string"},
            "days": {"type": "integer"},
            "title": {"type": "string"}, "text": {"type": "string", "description": "For message: the message."},
        },
        "required": ["kind"],
    },
}


def summary_for_model(panel: dict, summary: str) -> str:
    return ("Shown under your reply: '" + panel["title"] + "'. The coach can read every row - do not list them "
            "again; say what matters in a sentence or two.\nWhat it shows:\n" + (summary or "")[:3500])

