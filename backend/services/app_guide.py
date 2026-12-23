"""Where things are in the app, for "how do I...?" questions in the chat.

Kept short and to what the pages actually show; the staff answer from it and
add a button to the page (open_page) rather than describing menus at length.
"""

PAGES = [
    ("home", "/", "Home (Today)",
     "Today's sessions and what needs doing next."),
    ("squad", "/swimmers", "Squad",
     "Every swimmer. Open one for their page: profile, times and PBs, goals, right-now notes, plans. Add a "
     "swimmer from here."),
    ("calendar", "/calendar", "Calendar",
     "Sessions by date. Pick a session to write its plan in the Session Builder or open it; cancel one occurrence."),
    ("plan", "/plan", "Plan",
     "The planning hub: recent sessions, written sessions, and the way into the Session Builder and season plan."),
    ("session_builder_new", "/builder/new", "Session Builder",
     "Write a session in the coach's notation: the Text view takes the whole session typed or pasted as a sheet "
     "(a heading per block, groups in brackets), Plan shows it as rows. Jess can draft it from a brief; the staff pin comments on lines. "
     "Mark it Ready when it is done. Right-now notes show here. "
     "A block can be sent to the LaneWatch stopwatch (its menu, or the stopwatch button poolside) as a file: one watch per group, "
     "each picking the 1st or 2nd time line by line, talks included; imported in LaneWatch with + held, Import Set. "
     "Session details hold notes printed at the bottom of the PDF and a PDF look (Plain or Christmas)."),
    ("sessions", "/sessions", "Sessions (Session Log)",
     "Past and coming sessions. Open one to run it poolside, take its register, or debrief it."),
    ("season_planner", "/season", "Season Planner",
     "The season: groups, phases, weekly loads, the Weeks tab, and meets on the plan."),
    ("planning", "/planning", "Planning",
     "The planning conversation with Graham and the staff, beside the picture of the year it produces."),
    ("meets", "/meets", "Meets",
     "Upcoming and past galas. Import a gala calendar or add one. Open a gala for its page."),
    ("meet_page", "/meets/{id}", "A gala's page",
     "Meet details (Edit), including who can enter (open, qualifying times, para swimmers only, or selected "
     "swimmers; the add-swimmer list shows who can), the competition timetable (add from a schedule PDF or image), entries and target "
     "times, qualification standards and the squad comparison, results and relays, race analysis, and the "
     "Day sheet button for the printable day-by-day sheet."),
    ("schedule", "/schedule", "Pool Schedule",
     "The weekly timetable of pool slots: times, squads, pool conditions and which swimmers usually come."),
    ("import", "/import", "Import Data",
     "Bring in data: swimrankings exports and club results files (times), the roster CSV, Excel session plans, "
     "whiteboard photos of sessions, and profile imports."),
    ("history_import", "/history-import", "Your old sessions",
     "Maggie reads folders of old session files (Excel, Word, PDF) into the app and asks when unsure."),
    ("workbooks", "/workbooks", "Staff workbooks",
     "What each member of staff has written down about the squad, version by version; read, edit or undo."),
    ("coaching_context", "/context", "Coaching Context",
     "The coach's own philosophy and context the staff read before they answer."),
    ("check_ins", "/coach-checkins", "Coaching check-ins", "Regular check-ins with the coach."),
    ("inbox", "/assistant", "Inbox", "What the assistant has waiting for the coach."),
    ("settings", "/settings", "Settings",
     "The usual intensity scale, Session Builder options, automatic reflection prompts, LaneWatch, and AI cost "
     "(this month so far, per day, cost by operation)."),
    ("intensity_scales", "/settings/intensity-scales", "Your intensity system",
     "The coach's own (not the club's): the scale they plan in, their own scales, and the zone names reports, "
     "printouts and the staff use. Changing them changes only how sessions are shown, never the sessions; "
     "one session can use another scale from the Session Builder's session details."),
    ("session_print", "/settings/session-presentation", "Club look",
     "The club's name, logo and colour, used across the app and on every printout."),
    ("ai_usage", "/ai-operations", "AI Operations", "The AI jobs that have run and their cost."),
    ("help", "/help", "How the app works", "The staff, what each does, and how their work joins up."),
]

LOOP = (
    "The weekly loop: plan the season (Season Planner) -> write the session (Session Builder; Jess can draft) -> "
    "take the register (who came, which group, how they went; it is what the staff learn from) -> the staff "
    "update their workbooks from what happened."
)

ALSO = (
    "In this chat the coach can also say things like 'register for tonight' (opens the register), 'cancel "
    "Thursday's session', ask any of the staff by name, or attach a photo of a results sheet or timetable."
)


def guide() -> dict:
    return {
        "pages": [{"page": key, "path": path, "name": name, "what": what} for key, path, name, what in PAGES],
        "how_it_fits": LOOP,
        "in_the_chat": ALSO,
        "note": "Answer in a sentence or two and add an open_page button to the page.",
    }


TOOL = {
    "name": "get_app_guide",
    "description": (
        "Where things are in the app and what each page is for. Use for 'how do I...', 'where do I...', "
        "'can the app...' questions, then add an open_page button to the page."
    ),
    "input_schema": {"type": "object", "properties": {}, "required": []},
}
