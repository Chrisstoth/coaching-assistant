"""The main chat as a staff meeting.

The coach talks; the member of staff whose job it is answers, in their own
name, from the app's own data. Picking who answers is done from what the coach
means, by a cheap chair call (or straight away when the coach names someone),
never from keywords.

Whoever answers can:
- read anything the pages show (claude_service.get_tools, staff_tools);
- put a change in front of the coach as a card to tick (staff_actions) -
  nothing changes before the tick;
- add a button that opens the right page at the right place;
- ask one colleague, whose answer appears as their own note;
- run their own specialist job: Graham plans a taper or reviews a block,
  Tom analyses a gala, Fiona reviews how a swimmer is adapting, Jess drafts a
  session into the Session Builder.

After the reply, the rest of the staff are given the exchange and speak only if
they have something to add (the page calls staff_room.convene, leaving out
whoever answered).
"""

from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable, Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import staff_tools
from backend.services.staff_room import (
    ROLE_ORDER, ROSTER, Subject, _ask, _budget, _specialist_system, _specialist_user, _store,
    COACH_NUMBERS, addressed_roles, briefing, clean_contribution, find_mentioned_swimmers, naive_time, new_swimmer_lines,
    note_line, nothing_to_go_on, open_questions, role_context, strip_ids, thread_notes,
)

DESK = "desk"

# A reply sent as it is written (Talk mode): where each finished sentence goes.
# Set for the request by ``live``; nothing else changes.
_live: ContextVar = ContextVar("staff_meeting_live", default=None)


@contextmanager
def live(emit: Callable[[dict], None]):
    """While this is open, whoever answers sends each sentence to ``emit`` as
    {"type": "sentence", "text": ..., "speaker": ...} the moment it is written."""
    token = _live.set(emit)
    try:
        yield
    finally:
        _live.reset(token)
MAX_ROUNDS = 5


def staff_meeting_enabled() -> bool:
    return os.getenv("STAFF_MEETING", "on").strip().lower() not in ("off", "0", "false")


def speaker_label(role: Optional[str]) -> Optional[str]:
    r = ROSTER.get(role or "")
    return f"{r.name}, {r.title}" if r else None


# ---------------------------------------------------------------------------
# Who answers
# ---------------------------------------------------------------------------

_LEAD_CHAIR = """You run the front desk of a swimming club's coaching staff. The head coach has just said
something. Decide which ONE member of staff should answer it.

Staff:
{roster}
- desk: greetings, thanks, how to use the app, or anything that is nobody's in particular.

Pick by what the coach means, not by the words used:
- a gala - who is entered, the schedule, the timetable, entering or withdrawing swims, recording results: meets
- how a swimmer races - times, splits, PBs, realistic targets, qualifying: analyst
- training load, fatigue, recovery, injury and illness, how a swimmer is adapting: physiologist
- attendance, who is away, groups, the swimmer as a person, welfare, school: manager
- the season, blocks, weeks, peaks, tapers: planner
- writing, changing, moving, copying or readying a session: sessions
- training out of the pool - gym, strength, circuits, core, mobility - and soreness from it: land
The conversation so far was led by: {last}. Keep them if the coach is carrying on the same
subject; change when the subject has moved.

Under OPEN QUESTIONS are questions the staff put to the coach on the screen. If the coach's words
answer one of them, say whose it was in "answering" (the role key); pick the lead by what the answer
needs, which may be someone else. Otherwise "answering" is null.

If the same message ALSO asks for something that is plainly another member's job - the coach answers
the physiologist and asks to see the session written down, which is sessions - name them in "also" with
the task in a few words; they do it straight after the lead. Otherwise "also" is null.

Return JSON only: {{"lead": "role key", "answering": "role key or null", "also": "role key or null",
"task": "the other job, or null"}}"""

_NAMED_CHAIR = """You run the front desk of a swimming club's coaching staff. The head coach has just spoken
to {named} by name, and they will answer. Staff:
{roster}

Does the same message ALSO ask for something that is plainly another member's job? For example, the
coach answers the physiologist and asks to see the session written down: that is sessions. A reply to
{named} alone, or a question for them, is not.

Return JSON only: {{"also": "role key or null", "task": "the other job in a few words, or null"}}"""


def last_speaker(db: DBSession, thread_id: Optional[int]) -> Optional[str]:
    if not thread_id:
        return None
    row = db.query(models.CoachAIMessage.speaker).filter(
        models.CoachAIMessage.thread_id == thread_id,
        models.CoachAIMessage.role == "assistant",
    ).order_by(models.CoachAIMessage.id.desc()).first()
    return row[0] if row else None


def choose_lead(db: DBSession, text: str, recent: list, last: Optional[str]) -> str:
    """Who answers: whoever the coach named, else the chair's pick by meaning."""
    return lead_and_answer(db, text, recent, last).lead


@dataclass
class Routing:
    lead: str
    answering: Optional[models.StaffNote] = None   # the staff question the coach's words answer
    also: Optional[str] = None                     # someone else with a job in the same message
    task: str = ""


def lead_and_answer(db: DBSession, text: str, recent: list, last: Optional[str],
                    questions: Optional[list] = None) -> Routing:
    """Who answers, which open question from the staff (a StaffNote) the
    coach's words answer, and anyone else the message gives a job to.

    Whoever the coach named leads. Naming someone used to send the whole
    message to them - "Fiona, you've misunderstood; I'd like to see it written
    down" went to Fiona, who cannot write sessions, and nothing was written.
    So when the coach turns from whoever was leading to someone else by name,
    the chair is asked whether the message still has a job for someone."""
    questions = list(questions or [])
    roster = "\n".join(f"- {k}: {ROSTER[k].name}, {ROSTER[k].title}. {ROSTER[k].remit[:200]}" for k in ROLE_ORDER)
    convo = "\n".join(f"{m['role']}: {str(m['content'])[:300]}" for m in recent[-4:]) or "(nothing yet)"
    named = addressed_roles(text, db)
    if named:
        asked = [q for q in questions if q.role == named[0]]
        route = Routing(named[0], asked[-1] if asked else None)
        if last in ROSTER and last not in named:
            result = _ask(_NAMED_CHAIR.format(named=ROSTER[named[0]].label, roster=roster),
                          f"RECENT:\n{convo}\n\nTHE COACH NOW SAYS:\n{text}", 120, "staff_front_desk") or {}
            _also(route, result)
        return route
    who = ROSTER[last].label if last in ROSTER else "nobody yet"
    asking = ""
    if questions:
        asking = "\n\nOPEN QUESTIONS:\n" + "\n".join(
            f"- {q.role} ({ROSTER[q.role].name}): {q.question} [said: {q.message[:200]}]" for q in questions[-4:])
    result = _ask(_LEAD_CHAIR.format(roster=roster, last=who),
                  f"RECENT:\n{convo}{asking}\n\nTHE COACH NOW SAYS:\n{text}", 200, "staff_front_desk") or {}
    lead = str(result.get("lead") or "").strip().lower()
    if lead not in ROSTER and lead != DESK:
        lead = last if last in ROSTER else DESK
    answering = str(result.get("answering") or "").strip().lower()
    asked = [q for q in questions if q.role == answering]
    route = Routing(lead, asked[-1] if asked else None)
    _also(route, result)
    return route


def _also(route: Routing, result: dict) -> None:
    also = str(result.get("also") or "").strip().lower()
    task = str(result.get("task") or "").strip()
    if also in ROSTER and also != route.lead and task.lower() != "null":
        route.also, route.task = also, task[:300]


ALSO_FOLLOWS = ("{who} will do this straight after you, because it is their job: {task}. Do not do it and do "
                "not say it is done; answer your own part.")
ALSO_YOURS = ("THE COACH ALSO ASKED FOR SOMETHING THAT IS YOUR JOB: {task}. {lead} has answered the rest of "
              "the message. Do your part now, with your tools, and keep it short.")


def picked_roles(value) -> list:
    """The staff the coach ticked for this conversation, in the roster's order.
    Takes a list, or "physiologist,analyst" from a form."""
    if isinstance(value, str):
        value = value.split(",")
    wanted = {str(v).strip().lower() for v in value or []}
    return [role for role in ROLE_ORDER if role in wanted]


def speakers_for(db: DBSession, text: str, picked: list) -> list:
    """With staff ticked, who answers this message: anyone the coach names in
    it, else everyone ticked."""
    return addressed_roles(text, db) or list(picked)


_PICKED = """THE COACH CHOSE WHO IS IN THIS CONVERSATION: {names}.
- It is a conversation: answer the question from your own expertise, and give your opinion. Do not
  stop at what the app holds.
- Keep to your own remit; the others answer for theirs."""

_SECOND = """A SECOND OPINION
The head coach asked several of their staff. You are {who}. Your remit: {remit}
A colleague has already answered the coach's last message. Choose ONE:
- "quiet": that answer covers it and you have nothing of substance to add from your remit.
- "view": you can add something, or disagree, using what is in front of you. This is the usual choice.
  Say it to the coach in two to four sentences, in plain coaching language, without repeating what has
  been said, without your name, and without inventing data.
- "full": only if a specific fact you do not have would change what you say and the app would hold it
  (attendance, sessions, times, load, the plan, a gala), or the coach asked for a table or a change
  that is yours. Name exactly what you need.
You cannot look anything up or change anything in this step.
Return JSON only: {{"choice": "quiet" | "view" | "full", "view": "what you say, or null",
"need": "what you need to look up, or null"}}"""


def second_opinion(db: DBSession, *, role: str, thread_id: Optional[int], rows: list, system_stable: str,
                   system_tail: list, can_suggest: Optional[list] = None, invited: bool = False,
                   spoken: bool = False) -> dict:
    """A colleague's short, tool-free look at an answer: stay quiet, give a view,
    or ask to do the full job. Anything unreadable counts as asking for it."""
    from backend.routers.ai_chat import _cacheable_system
    from backend.services.claude_service import MODEL, get_client, response_text
    from backend.services.staff_room import _parse_json

    messages = conversation_for_model(db, thread_id, rows)
    subject = subject_for(db, messages)
    r = ROSTER[role]
    talk = "\n\n".join(f"{'COACH' if m['role'] == 'user' else 'STAFF'}: {str(m['content'])[:2000]}"
                       for m in messages[-8:])
    facts = "\n\n".join(part for part in (briefing(db, subject, thread_id), role_context(role, db, subject)) if part)
    # The coach's principles stay in the cached half, shared by everyone asked.
    ask = _SECOND.format(who=r.label, remit=r.remit)
    if can_suggest:
        ask += _SUGGEST.format(names=", ".join(f"{k} ({ROSTER[k].title})" for k in can_suggest))
        ask += '\nAdd to the JSON: "suggest": {"role": "role key", "reason": "what they would add"} or null.'
    if invited:
        ask += "\nThe coach has just asked for you by name, so do not choose \"quiet\"."
    if spoken:
        ask += ("\nYour view is read out to the coach in your voice: one or two short sentences, as you would "
                "say them, with no lists or symbols.")
    system = _cacheable_system(system_stable, list(system_tail) + [ask])
    response = get_client().messages.create(
        operation=f"staff_second_{role}", model=MODEL, effort="low", max_tokens=1200, system=system,
        messages=[{"role": "user", "content": f"THE CONVERSATION:\n{talk}\n\nWHAT YOU HAVE:\n{facts}"}],
    )
    try:
        raw = _parse_json(response_text(response)) or {}
    except ValueError:
        raw = {}
    choice = str(raw.get("choice") or "").strip().lower()
    view = clean_reply(str(raw.get("view") or "").strip())
    if choice == "quiet" and not invited:
        return {"choice": "quiet", "reply": "Nothing to add to that.", "swimmer_ids": subject.swimmer_ids}
    if choice == "view" and view and view.lower() != "null":
        wanted = raw.get("suggest") if isinstance(raw.get("suggest"), dict) else {}
        return {"choice": "view", "reply": view, "swimmer_ids": subject.swimmer_ids,
                "suggestion": _suggestion(wanted.get("role"), wanted.get("reason"), can_suggest or [])}
    need = str(raw.get("need") or "").strip()
    return {"choice": "full", "need": "" if need.lower() == "null" else need[:400]}


def _suggestion(role, reason, allowed: list) -> Optional[dict]:
    """A colleague the coach could add: offered as a button, never brought in."""
    role = str(role or "").strip().lower()
    reason = " ".join(str(reason or "").split())[:200]
    return {"ask": role, "why": reason} if role in allowed and reason else None


def suggested_since_asked(rows: list) -> list:
    """The roles already suggested in answer to the coach's last message."""
    found = []
    for row in reversed(rows):
        if row.role == "user":
            break
        found += [link["ask"] for link in row.links or [] if link.get("ask")]
    return found


_SUGGEST = """

You may also suggest one colleague the coach has not included, if their remit would change the answer.
Give the specific thing they would add; a general "might have a view" does not count. Usually suggest
nobody. Colleagues you can suggest: {names}."""


def _suggest_tool(roles: list) -> dict:
    return {
        "name": "suggest_colleague",
        "description": (
            "Put a button under your reply that lets the coach add one colleague who is not in this "
            "conversation. Only when they would change the answer: name the specific thing they would add. "
            "Usually do not use it. It does not bring them in. Colleagues: "
            + ", ".join(f"{k} ({ROSTER[k].name}: {ROSTER[k].title})" for k in roles)
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "role": {"type": "string", "enum": roles},
                "reason": {"type": "string", "description": "One short line: what they would add."},
            },
            "required": ["role", "reason"],
        },
    }


_JOIN = ("(Staff meeting, not the coach speaking.) Your turn to answer the coach's last message. "
         "Your colleagues have already answered above: add your own view from your remit, say where "
         "you disagree, and do not repeat them.")


# ---------------------------------------------------------------------------
# What they are told
# ---------------------------------------------------------------------------

_LEAD_SYSTEM = """THE STAFF MEETING
The head coach is talking to their coaching staff. You are {who}, and this message is yours to answer.
Your remit: {remit}
Your colleagues: {colleagues}.

How you work:
- Answer from the app's data. Look things up with your tools; never ask the coach for something the app
  holds, and never say you don't have something before you have looked. A name that matches one swimmer
  is that swimmer, even misspelt.
- When the answer is a list of facts - who swims what and when, results, PBs, attendance, who is injured,
  sessions - use show: the app puts the real table under your reply. Then do not re-type it; say what
  matters in a sentence or two. Never write a schedule, list of times or results out yourself.
- Never do sums in your head: use calculate for conversions, splits, percentages, send-offs and totals.
- To change anything, use propose: it puts a card in front of the coach, who ticks it. A few small,
  easily undone ones happen straight away when the coach asked for them; the tool tells you. Say "done"
  only when it says so, otherwise "I've put up a card". Propose only what the coach asked for or what
  clearly follows. Several changes asked at once: propose them all, in the order they must happen (a
  move first), and the coach ticks them together.
- If part of it is a colleague's job, use ask_colleague (once per message): their answer appears to the
  coach under their own name, so do not repeat it, just build on it.
- Add a button with open_page when a page would help: the session in the Session Builder, the swimmer,
  the gala, tonight's register.
- Speak as yourself, in plain coaching language. Short: lead with the answer, then what matters.
  No preamble, do not start with your name, no sign-off. Swimmers by name, never by id.
- Do not narrate your look-ups ("let me check..."). Everything you write is shown to the coach as
  one answer, so write it once you have what you need.
- Never say something is written, saved, recorded or "on the page" unless a tool did it in this answer
  and said so. Writing a session down is Jess's (sessions) job alone: anyone else says Jess will put it
  on a card.
- {numbers}
- Thinking aloud is not an instruction. "I wonder if Josh should move up" is a conversation, not a card.
- "How do I..." or "where is..." about the app: get_app_guide, answer in a sentence, add the page button.
- Something for later that nobody can do now ("remind me to...", "Rhys needs to sort the relays by
  Friday"): add_job, and say it is on the list. "What's on this week": get_round_up, or show round_up."""

_DESK_SYSTEM = """THE STAFF MEETING
The head coach is talking to their coaching staff. You are on the front desk: this message is general
or nobody's in particular. Staff: {colleagues}.
Answer briefly from the app's data, using your tools. If it turns out to be one of the staff's jobs,
ask_colleague so they answer it. Add an open_page button when a page would help. No preamble.
For any list of facts use show (the app's own table under your reply) and do not re-type it; for any
sum use calculate. "How do I..." questions about the app: get_app_guide, then an open_page button."""


# What each of them reaches for first.
ROLE_HINTS = {
    "meets": ("For a gala: show gala_by_day or gala_by_swimmer for who swims what and when, gala_clashes for "
              "tight turnarounds, entry_check before entries close, gala_results once it is swum; add the "
              "day_sheet button for the printable sheet."),
    "manager": ("Who was off (or in) at a session: propose record_attendance - 'tonight' is today's session. "
                "A message for parents, a swimmer or the squad: write it and use show with kind message, so "
                "the coach can copy it; nothing is ever sent from the app, so never say it has been. "
                "show attendance and right_now for squad-wide lists."),
    "analyst": ("show race_compare to put a race beside the PB lap by lap, pbs for a swimmer's bests, "
                "gala_results for a gala; calculate for conversions and target splits."),
    "physiologist": "show right_now for who is injured, ill or away.",
    "sessions": ("show sessions for what is written and ready; calculate for send-offs and set distances. "
                 "To change what is written (or a draft still on its card) use draft_session with only the "
                 "change as the brief. A plan saved to the wrong session: propose move_session. 'The session "
                 "we just did' is the latest one before the time now - look it up, and ask only if two fit. "
                 "The coach READING A SESSION OUT, part by part: after each part, draft_session with only the "
                 "new part as the brief - 'The coach is reading this session out. Add this part as its own "
                 "block (name it: Warm up, Main set...), exactly as said, nothing added or changed, no other "
                 "blocks: ...' then their words, with send-offs, rest, rounds, heart rates and effort as said, "
                 "and the group if they named one. Each draft builds on the card before, so the card always "
                 "holds the whole session to date and nothing is lost if the talk turns. Then read the new "
                 "part back in a sentence and ask what's next."),
    "planner": "show sessions for the weeks ahead; calculate for any sums.",
    "land": ("get_land_training for what a swimmer (or the squad) shares; get_sessions for the swims around it. "
             "If nothing is shared, say so in a sentence and answer the general question if there is one."),
}


SPOKEN = ("SPOKEN: the coach is listening, not reading - your reply is read out in your voice as you write "
          "it. Two or three short sentences, said the way you would say it on the poolside: no lists, headings, "
          "symbols or brackets, and times said as you would say them. If you need to look something up first, "
          "start with a few words saying what you are checking (\"I'll check Thursday's session.\"), then look. "
          "A table you show stays on the screen: say it is there rather than reading it out. A card you put up "
          "is read out after you, so don't describe it.")


def _time_now() -> str:
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("Europe/London"))
    except Exception:  # noqa: BLE001 - no time zone data: the server's clock
        now = datetime.now()
    return f"TIME NOW: {now.strftime('%H:%M')}"


def lead_system(role: str) -> str:
    colleagues = ", ".join(f"{ROSTER[k].name} ({k}, {ROSTER[k].title})" for k in ROLE_ORDER if k != role)
    if role == DESK:
        return _DESK_SYSTEM.format(colleagues=colleagues)
    r = ROSTER[role]
    text = _LEAD_SYSTEM.format(who=r.label, remit=r.remit, colleagues=colleagues, numbers=COACH_NUMBERS)
    hint = ROLE_HINTS.get(role)
    return text + ("\n- " + hint if hint else "")


# ---------------------------------------------------------------------------
# Their tools
# ---------------------------------------------------------------------------

PAGES = {
    "swimmer": ("/swimmers/{id}", models.Swimmer),
    "meet": ("/meets/{id}", models.Meet),
    "day_sheet": ("/meets/{id}/day-sheet", models.Meet),
    "session_builder": ("/builder/{id}", models.Session),
    "run_session": ("/sessions/{id}", models.Session),
    "register": ("/sessions/{id}/register", models.Session),
    "debrief": ("/debrief?session={id}", models.Session),
    "season_planner": ("/season", None),
    "planning": ("/planning", None),
    "calendar": ("/calendar", None),
    "meets": ("/meets", None),
    "squad": ("/swimmers", None),
    "home": ("/", None),
}
# Every other page the app guide knows, by its key (schedule, import, settings...).
from backend.services.app_guide import PAGES as _GUIDE_PAGES  # noqa: E402
for _key, _path, _name, _what in _GUIDE_PAGES:
    if "{" not in _path:
        PAGES.setdefault(_key, (_path, None))


def _propose_tool(role: str) -> Optional[dict]:
    from backend.services.staff_actions import actions_for
    specs = actions_for(role)
    if not specs:
        return None
    kinds = "\n".join(f"- {spec.type} ('{spec.label}'): {spec.schema}" for spec in specs)
    return {
        "name": "propose",
        "description": (
            "Put a change in front of the coach as a card they tick; nothing changes until they do, except "
            "small undoable ones the coach asked for, which the answer will say are done. "
            "Use ids from your tools. If the answer says the card could not be made, fix it and try again "
            "or tell the coach what is missing. Your actions:\n" + kinds
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "object", "description": "One action object as described."},
                "note": {"type": "string", "description": "One line for the card: what and why."},
                "coach_asked": {"type": "boolean", "description": (
                    "True only if the coach told you to make this change. False if it is your idea, or you "
                    "are not certain which swimmer or session they meant.")},
            },
            "required": ["action", "note"],
        },
    }


OPEN_PAGE = {
    "name": "open_page",
    "description": (
        "Add a button under your reply that opens a page of the app. session_builder, run_session, "
        "register and debrief take a session id; swimmer a swimmer id; meet and day_sheet (the gala's "
        "printable day-by-day sheet) a meet id."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "page": {"type": "string", "enum": list(PAGES)},
            "id": {"type": "integer"},
            "label": {"type": "string", "description": "The button, e.g. 'Open Thursday's session'."},
        },
        "required": ["page", "label"],
    },
}


def _ask_colleague_tool(role: str) -> dict:
    return {
        "name": "ask_colleague",
        "description": "Bring in one colleague for their view or their action. Their answer goes to the coach under their name.",
        "input_schema": {
            "type": "object",
            "properties": {
                "role": {"type": "string", "enum": [k for k in ROLE_ORDER if k != role]},
                "question": {"type": "string"},
            },
            "required": ["role", "question"],
        },
    }


_SKILLS = {
    "planner": [
        {"name": "plan_taper", "description": "Plan a swimmer's taper into a gala. Long; shown to the coach in full.",
         "input_schema": {"type": "object", "properties": {
             "swimmer_id": {"type": "integer"}, "meet_id": {"type": "integer"}}, "required": ["swimmer_id"]}},
        {"name": "review_block", "description": "Review how the current (or a given) training block is going. Long; shown in full.",
         "input_schema": {"type": "object", "properties": {"block_id": {"type": "integer"}}, "required": []}},
        {"name": "plan_week", "description": "Draft a week's plan for the coach to review and save.",
         "input_schema": {"type": "object", "properties": {
             "week_start": {"type": "string", "description": "YYYY-MM-DD"},
             "what_the_coach_wants": {"type": "string"}}, "required": ["what_the_coach_wants"]}},
    ],
    "analyst": [
        {"name": "analyse_gala", "description": "Full race analysis of a gala that has been swum. Long; shown in full.",
         "input_schema": {"type": "object", "properties": {"meet_id": {"type": "integer"}}, "required": ["meet_id"]}},
    ],
    "physiologist": [
        {"name": "review_adaptation", "description": "A full review of how one swimmer is adapting to training. Long; shown in full.",
         "input_schema": {"type": "object", "properties": {"swimmer_id": {"type": "integer"}}, "required": ["swimmer_id"]}},
    ],
    "sessions": [
        {"name": "draft_session",
         "description": ("Write a session from the coach's brief, or change the one already there or on its "
                         "card (the brief is then just the change), in the Session Builder notation and the "
                         "coach's style, and put it up as a card to write into the session. Give the session "
                         "id, or its date (and start time if there are two that day)."),
         "input_schema": {"type": "object", "properties": {
             "session_id": {"type": "integer"},
             "date": {"type": "string", "description": "YYYY-MM-DD"},
             "start_time": {"type": "string", "description": "HH:MM"},
             "brief": {"type": "string", "description": "What the coach wants the session to do, in their words."}},
             "required": ["brief"]}},
    ],
}


def tools_for(role: str) -> list:
    from backend.services.claude_service import get_tools
    from backend.services import jobs, panels
    tools = list(get_tools()) + [panels.TOOL, OPEN_PAGE, _ask_colleague_tool(role),
                                 jobs.ADD_JOB, jobs.FINISH_JOB, jobs.GET_ROUND_UP]
    propose = _propose_tool(role) if role != DESK else None
    if propose:
        tools.append(propose)
    tools += _SKILLS.get(role, [])
    return tools


# ---------------------------------------------------------------------------
# A turn
# ---------------------------------------------------------------------------

class Turn:
    """What one answer produced besides its words."""

    def __init__(self, db: DBSession, role: str, text: str, thread_id: Optional[int], subject: Subject):
        self.db, self.role, self.text, self.thread_id, self.subject = db, role, text, thread_id, subject
        self.links: list = []
        self.panels: list = []
        self._galas_checked: set = set()
        self.notes: list = []
        self.extra: list = []           # a specialist job's full write-up, shown after the reply
        self.skill_result: Optional[dict] = None
        self.consulted = False
        self.can_suggest: list = []
        self.suggestion: Optional[dict] = None
        self.tools_called: set = set()

    # -- proposals -----------------------------------------------------------

    def _card(self, role: str, action: dict, note: str, coach_asked: bool = False) -> str:
        from backend.services.staff_actions import ACTIONS, actions_for
        from backend.services.staff_room import Contribution
        spec = ACTIONS.get(str((action or {}).get("type") or ""))
        if not spec or role not in spec.roles:
            return "Not one of your actions. Yours are: " + ", ".join(s.type for s in actions_for(role))
        swimmer_ids = [i for i in [action.get("swimmer_id")] if isinstance(i, int)]
        contribution = Contribution(role, "observation", (note or spec.label)[:900], None, swimmer_ids, None,
                                    None, action)
        stored = _store(self.db, contribution, self.subject, topic=self.text, trigger="coach_message",
                        thread_id=self.thread_id, addressed_to="coach")
        if not stored.proposed_action:
            self.db.rollback()
            reason = stored.message.split("(I wanted to", 1)[-1].strip(" .)") if "(I wanted to" in stored.message else ""
            return f"The card could not be made: {reason or 'the action did not check out'}. Fix it or tell the coach."
        self.db.commit()
        self.notes.append(stored)
        summary = "; ".join(stored.proposed_action.get("summary") or [])
        from backend.services.staff_actions import moved_to, runs_at_once
        if coach_asked and runs_at_once(stored.proposed_action, self.db):
            from backend.services.staff_room import apply_action as run_now
            done, _ = run_now(self.db, stored.id)
            if done.action_status != "applied":
                return f"It could not be done: {done.action_result}"
            now = ""
            if done.proposed_action.get("type") == "move_session":
                on = moved_to(done.proposed_action, self.db)
                now = f" The plan is now session id {on.id}; use that id for anything more on it." if on else ""
            return f"Done, with an Undo button for the coach: {done.action_result}{now}"
        return f"Card up in the chat, under your reply, for the coach to tick - '{stored.proposed_action['label']}': {summary[:600]}"

    # -- buttons ---------------------------------------------------------------

    def open_page(self, page: str, ident, label: str) -> str:
        spec = PAGES.get(page)
        if not spec:
            return "Unknown page."
        path, model = spec
        if model is not None:
            try:
                ident = int(ident)
            except (TypeError, ValueError):
                return f"{page} needs an id."
            if not self.db.get(model, ident):
                return f"There is no {page.replace('_', ' ')} with id {ident}."
            path = path.format(id=ident)
        link = {"label": str(label or "Open")[:60], "to": path}
        if link not in self.links:
            self.links.append(link)
        return "Button added."

    # -- tables from the app ------------------------------------------------------

    def show(self, args: dict) -> str:
        from backend.services import panels
        if str(args.get("kind") or "").startswith(("gala", "entry")):
            named = self._other_gala(args)
            if named:
                return self._gala_warning(named) + " Nothing was shown; show it again with the right meet_id."
        try:
            panel, summary = panels.build(str(args.get("kind") or ""), args, self.db)
        except panels.PanelError as exc:
            return f"Could not show that: {exc}"
        if len(self.panels) >= 4:
            return "That's enough tables for one answer; comment on what is shown."
        self.panels.append(panel)
        return panels.summary_for_model(panel, summary)

    # -- the job list -------------------------------------------------------------

    def add_job(self, args: dict) -> str:
        from backend.services import jobs
        try:
            job = jobs.add_job(
                self.db, title=str(args.get("title") or ""), owner=str(args.get("owner") or "coach"),
                due=staff_tools._as_date(args.get("due")), detail=args.get("detail"),
                swimmer_ids=args.get("swimmer_ids"), meet_id=args.get("meet_id"), thread_id=self.thread_id,
                added_by=self.role if self.role in ROSTER else "desk")
        except jobs.JobError as exc:
            return str(exc)
        who = "the coach's" if job.owner == "coach" else f"{ROSTER[job.owner].name}'s"
        return f"On the job list as {who} (job {job.id}): {job.title}. It shows on Home."

    def finish_job(self, args: dict) -> str:
        from backend.services import jobs
        try:
            job = jobs.finish_job(self.db, int(args.get("job_id") or 0), str(args.get("status") or "done"),
                                  args.get("note"))
        except (jobs.JobError, ValueError) as exc:
            return str(exc)
        return f"Job {job.id} is {job.status}: {job.title}."

    # -- a colleague -------------------------------------------------------------

    def ask_colleague(self, target: str, question: str) -> str:
        if target not in ROSTER or target == self.role:
            return "Ask one of your colleagues by role key."
        if self.consulted:
            return "You have already brought someone in this time; answer with what you have."
        if target in nothing_to_go_on(self.db, self.subject):
            return f"{ROSTER[target].name} has nothing to go on here: no land training is shared. Answer without it."
        self.consulted = True
        asker = ROSTER[self.role].label if self.role in ROSTER else "The front desk"
        raw = _ask(
            _specialist_system(target),
            _specialist_user(self.text, "consult", briefing(self.db, self.subject, self.thread_id),
                             role_context(target, self.db, self.subject),
                             f"{asker} asks you: {question}", None),
            _budget(target), f"staff_{target}",
        )
        answer = clean_contribution(target, raw, set(self.subject.swimmer_ids or []), force=True)
        if not answer:
            return f"{ROSTER[target].name} had nothing to add."
        note = _store(self.db, answer, self.subject, topic=self.text, trigger="consult",
                      thread_id=self.thread_id, addressed_to=self.role if self.role in ROSTER else "coach")
        self.db.commit()
        self.notes.append(note)
        card = f" They put up a card: {note.proposed_action['label']}." if note.proposed_action else ""
        return f"{ROSTER[target].name} says (the coach sees this): {note.message}{card}"

    def suggest_colleague(self, args: dict) -> str:
        if self.suggestion:
            return "You have suggested someone already; one is enough."
        self.suggestion = _suggestion(args.get("role"), args.get("reason"), self.can_suggest)
        if not self.suggestion:
            return "Suggest a colleague who is not in the conversation, with what they would add."
        return "Offered to the coach as a button. Do not mention it again in your reply."

    # -- specialist jobs ----------------------------------------------------------

    def _shown(self, reply: str, result: Optional[dict] = None) -> str:
        self.extra.append(reply)
        if result:
            self.skill_result = result
        return ("Done: the full write-up is shown to the coach under your reply. Add at most two sentences: "
                "the headline, and anything you would do about it.\n\n" + reply[:3000])

    def skill(self, name: str, args: dict) -> str:
        from backend.routers import skills
        db = self.db
        context = f"The coach said: {self.text}"
        if name == "plan_taper":
            swimmer = db.get(models.Swimmer, int(args["swimmer_id"]))
            if not swimmer:
                return "No such swimmer."
            out = skills.run_plan_taper(swimmer.name, db, meet_id=args.get("meet_id"), coach_context=context)
            self.open_page("swimmer", swimmer.id, f"{swimmer.name}'s page")
            return self._shown(out["reply"], {"type": "taper_plan", "swimmer_id": swimmer.id,
                                              "swimmer_name": swimmer.name})
        if name == "review_block":
            block_id = args.get("block_id") or _current_block_id(db)
            if not block_id:
                return "There is no training block in the season plan to review."
            out = skills.run_block_review(int(block_id), db, coach_context=context)
            return self._shown(out["reply"], {"type": "block_review", "block_id": out.get("block_id"),
                                              "block_name": out.get("block_name")})
        if name == "plan_week":
            week = staff_tools._as_date(args.get("week_start"))
            out = skills.run_plan_micro(str(args.get("what_the_coach_wants") or self.text), db,
                                        week_start=week, coach_context=context)
            return self._shown(out["reply"], {"type": "micro_plan", "draft": out.get("draft")} if out.get("draft") else None)
        if name == "analyse_gala":
            meet = db.get(models.Meet, int(args["meet_id"]))
            if not meet:
                return "No such gala."
            out = skills.run_race_analysis(meet.id, db, coach_context=context)
            self.open_page("meet", meet.id, meet.name)
            return self._shown(out["reply"], {"type": "race_analysis", "meet_id": meet.id, "meet_name": meet.name})
        if name == "review_adaptation":
            swimmer = db.get(models.Swimmer, int(args["swimmer_id"]))
            if not swimmer:
                return "No such swimmer."
            out = skills.run_adaptation_review(swimmer.name, db, save_to_profile=False, coach_context=context)
            self.open_page("swimmer", swimmer.id, f"{swimmer.name}'s page")
            return self._shown(out["reply"], {"type": "adaptation_review", "swimmer_id": swimmer.id,
                                              "swimmer_name": swimmer.name})
        if name == "draft_session":
            return self.draft_session(args)
        return "Unknown job."

    def draft_session(self, args: dict) -> str:
        from backend.services import builder_staff, session_builder as B
        session, problem = find_session(self.db, args)
        if not session:
            return problem
        brief = str(args.get("brief") or self.text).strip()
        current = B.builder_for(self.db, session)
        # A change to a draft not written in yet starts from that draft.
        from backend.services.staff_actions import pending_draft
        waiting = pending_draft(self.db, session.id)
        if waiting:
            current["blocks"] = waiting["blocks"]
            current["title"] = waiting.get("title") or current.get("title")
        draft = builder_staff.draft(self.db, session, current, brief)
        if not any(b.get("items") for b in draft.get("blocks") or []):
            return "The draft came back empty; ask the coach for a clearer brief."
        action = {"type": "write_session", "session_id": session.id, "title": draft.get("title"),
                  "aims": draft.get("aims") or [], "blocks": draft["blocks"]}
        note = draft.get("note") or f"A draft for {session.date.strftime('%A')} from your brief."
        from backend.services.staff_actions import _session_label
        where = _session_label(session)
        result = (f"Drafted the session for {where} (id {session.id}); the button to open it in the Session "
                  f"Builder is already under your reply. " + self._card("sessions", action, note)
                  + f"\nTell the coach in a sentence or two which session it is for ({where}, said plainly), "
                    "what is in it, and that it is NOT written in yet: it goes in when they tap Write it in on "
                    "the card. Never say it is done or saved.")
        self.open_page("session_builder", session.id, f"Open {session.date.strftime('%A')}'s session")
        flagged = draft.get("flagged") or []
        if flagged:
            result += "\nLines that did not read as sets (mention them): " + "; ".join(flagged[:5])
        return result

    # -- the coach's own words win -------------------------------------------------

    def _other_gala(self, args: dict) -> Optional[models.Meet]:
        """The gala the coach's message plainly names, when the look-up asked
        for a different one - the model sometimes swaps in a gala it already
        knows for the one the coach named. None when they agree."""
        named = staff_tools.meet_named(self.text, self.db)
        if not named or named.id in self._galas_checked:
            return None
        asked = None
        if args.get("meet_id"):
            asked = int(args["meet_id"])
        elif args.get("meet"):
            found = staff_tools.match_meets(str(args["meet"]), self.db)
            asked = found[0].id if len(found) == 1 else None
        if asked == named.id:
            return None
        self._galas_checked.add(named.id)    # say it once; the model may know better
        return named

    def _gala_warning(self, named: models.Meet) -> str:
        return (f"CHECK: the coach said \"{self.text[:120]}\", which names {named.name} (meet_id {named.id}) - "
                f"not the gala this looked up. Use meet_id {named.id} unless the conversation clearly means another.")

    def _check_gala(self, name: str, args: dict, output: str) -> str:
        if name != "get_meet":
            return output
        named = self._other_gala(args)
        return self._gala_warning(named) + "\n" + output if named else output

    # -- dispatch -------------------------------------------------------------------

    def run(self, name: str, args: dict) -> str:
        from backend.services.claude_service import execute_tool
        self.tools_called.add(name)
        try:
            if name == "propose":
                return self._card(self.role, args.get("action") or {}, str(args.get("note") or ""),
                                  args.get("coach_asked") is True)
            if name == "show":
                return self.show(args)
            if name == "add_job":
                return self.add_job(args)
            if name == "finish_job":
                return self.finish_job(args)
            if name == "get_round_up":
                from backend.services import jobs
                return staff_tools._dump(jobs.round_up(self.db))
            if name == "open_page":
                return self.open_page(str(args.get("page") or ""), args.get("id"), str(args.get("label") or ""))
            if name == "suggest_colleague":
                return self.suggest_colleague(args)
            if name == "ask_colleague":
                return self.ask_colleague(str(args.get("role") or ""), str(args.get("question") or ""))
            if any(name == tool["name"] for tool in _SKILLS.get(self.role, [])):
                return self.skill(name, args)
            return self._check_gala(name, args, execute_tool(name, args, self.db))
        except Exception as exc:  # noqa: BLE001 - a failed tool is told to the model, not the coach
            self.db.rollback()
            return f"That didn't work: {exc}"


def _current_block_id(db: DBSession) -> Optional[int]:
    today = date.today()
    current = db.query(models.SeasonBlock).filter(
        models.SeasonBlock.date_from <= today, models.SeasonBlock.date_to >= today,
    ).order_by(models.SeasonBlock.date_from).first()
    if current:
        return current.id
    recent = db.query(models.SeasonBlock).filter(models.SeasonBlock.date_to < today) \
        .order_by(models.SeasonBlock.date_to.desc()).first()
    return recent.id if recent else None


def find_session(db: DBSession, args: dict) -> tuple:
    """The session to write: by id, or by date (and time). A timetabled slot with
    no session yet gets one, the way opening it in the Session Builder would."""
    if args.get("session_id"):
        session = db.get(models.Session, int(args["session_id"]))
        if not session or session.status == "cancelled":
            return None, "That session isn't there or is cancelled."
        return session, None
    day = staff_tools._as_date(args.get("date"))
    if not day:
        return None, "Say which session: its id, or its date."
    time = str(args.get("start_time") or "")[:2]
    sessions = [s for s in db.query(models.Session).filter(models.Session.date == day,
                                                             models.Session.status != "cancelled").all()
                if not time or (s.start_time or "").startswith(time)]
    if len(sessions) == 1:
        return sessions[0], None
    if len(sessions) > 1:
        return None, "Two or more sessions that day - ask the coach which: " + ", ".join(
            f"id {s.id} at {s.start_time or '?'} ({s.squad or 'no squad'})" for s in sessions)
    slots = [s for s in db.query(models.PoolSlot).filter(models.PoolSlot.day_of_week == day.weekday(),
                                                         models.PoolSlot.active.is_(True)).all()
             if not time or (s.time or "").startswith(time)]
    if len(slots) != 1:
        if not slots:
            return None, f"There is no session or timetabled slot on {day.strftime('%A %d %b')}."
        return None, "More than one slot that day - ask the coach which: " + ", ".join(
            f"{s.time} ({s.squad or s.label or 'no squad'})" for s in slots)
    from backend.routers.session_builder import NewSession, new_session
    made = new_session(NewSession(date=day, pool_slot_id=slots[0].id), db)
    db.commit()
    return db.get(models.Session, made["id"]), None


_NAMES = "|".join(r.name for r in ROSTER.values() if r.name)
_TITLES = "|".join(r.title for r in ROSTER.values())
_SELF_NAME = re.compile(
    r"^\s*(?:\[(?:" + _NAMES + r")\b[^\]\n]{0,40}\]|(?:" + _NAMES + r")(?:,\s*(?:the\s+)?(?:" + _TITLES + r"))?:)\s*",
    re.IGNORECASE,
)


_CLAIM = re.compile(
    r"\b(?:(?:it|that|this|the session|session|the set|everything)(?:'s| is| has| have)(?: now| all)?(?: been)?"
    r" (?:written|saved|recorded|logged)\b"
    r"|\byou'?ll see it on the page\b"
    r"|\bI'?ve (?:now )?(?:written|saved|recorded|logged)\b)",
    re.IGNORECASE)


def unbacked_claim(reply: str, role: str, notes: list) -> str:
    """A correction when the reply says something is written or saved and
    nothing was saved this turn ("The session's written down now, you'll see
    it on the page" - from someone who cannot write sessions, with no card)."""
    if not _CLAIM.search(reply or ""):
        return ""
    if any(n.action_status == "applied" for n in notes or []):
        return ""
    if any((n.proposed_action or {}).get("type") == "write_session" for n in notes or []):
        return "To be clear, it isn't written in yet: it goes in when you tap Write it in on the card."
    if any(n.action_status == "proposed" for n in notes or []):
        return "To be clear, nothing has changed yet: it happens when you tick the card."
    if role == "sessions":
        return "To be clear, nothing has been written yet - say the word and I'll put it on a card."
    return "To be clear, nothing has been written or saved yet."


def clean_reply(text: str) -> str:
    """Drop a name tag the model copied from the history ("[Rhys, Meet Manager] ")."""
    return strip_ids(_SELF_NAME.sub("", text or "", count=1).strip())


def history_for_model(rows: list, notes: Optional[list] = None) -> list:
    """Stored messages as model turns, each staff reply tagged with who gave it.

    ``notes`` are the staff's notes and cards in the conversation. Without them
    the staff never see what was put up on the screen between replies - a card
    ticked, a colleague's question - and contradict it ("she's already in the
    system, no card needed" straight after adding her). Each goes after the
    reply that put it up, else after the last reply before it was written."""
    notes = list(notes or [])
    owner = {}
    for index, row in enumerate(rows):
        for note_id in (getattr(row, "note_ids", None) or []):
            owner[note_id] = index
    after = {}
    for note in notes:
        index = owner.get(note.id)
        if index is None:
            when = naive_time(getattr(note, "created_at", None))
            earlier = [i for i, row in enumerate(rows) if row.role == "assistant"
                       and when is not None and naive_time(row.created_at) is not None
                       and naive_time(row.created_at) <= when]
            index = earlier[-1] if earlier else None
        if index is not None:
            after.setdefault(index, []).append(note_line(note))
    out = []
    for index, row in enumerate(rows):
        content = row.message
        if row.role == "assistant" and getattr(row, "speaker", None) in ROSTER:
            content = f"[{speaker_label(row.speaker)}] {content}"
        if after.get(index):
            content = content + "\n\n" + "\n".join(after[index])
        out.append({"role": row.role, "content": content})
    return out


def conversation_for_model(db: DBSession, thread_id: Optional[int], rows: list) -> list:
    """The chat as model turns, with the staff's notes and cards where they fell."""
    since = rows[0].created_at if rows else None
    return history_for_model(rows, thread_notes(db, thread_id, since) if thread_id else [])


def subject_for(db: DBSession, messages: list) -> Subject:
    """Who the conversation is about, for the staff's own data."""
    from backend.services.staff_room import find_mentioned_swimmers
    ids = []
    for message in messages[-6:]:
        for swimmer in find_mentioned_swimmers(str(message.get("content") or ""), db):
            if swimmer.id not in ids:
                ids.append(swimmer.id)
    return Subject(swimmer_ids=ids[-4:])


PHOTO = """A PHOTO IS ATTACHED to the coach's message. Read it before you answer.
- A session on a whiteboard or paper: Jess writes it in - propose write_session with the sets as text in
  the coach's notation, block by block (or ask_colleague sessions to). Say which session it goes into.
- A results sheet: Rhys records them - propose record_results with each swimmer's time.
- A gala timetable or schedule: the gala page reads those itself ("Schedule PDF or image" under
  Competition timetable) - add an open_page button to the gala.
- Anything else: say what you see that matters and what you would do with it.
Read names and times exactly; if you cannot read one, say so rather than guess."""


def _with_image(messages: list, image: dict) -> list:
    """The last (coach's) message with the photo in front of its words."""
    if not messages or not image:
        return messages
    last = messages[-1]
    words = last["content"] if isinstance(last["content"], str) else ""
    words = words.replace("[Photo attached] ", "").replace("[Photo: session whiteboard]", "").strip()
    content = [{"type": "image", "source": {"type": "base64", "media_type": image["media_type"],
                                            "data": image["data"]}},
               {"type": "text", "text": words or "Here's a photo."}]
    return messages[:-1] + [{"role": "user", "content": content}]


def run_turn(db: DBSession, *, role: str, text: str, thread_id: Optional[int], messages: list,
             system_stable: str, system_tail: list, model: str, effort, max_tokens: int,
             brief: bool = False, image: Optional[dict] = None, picked: Optional[list] = None,
             can_suggest: Optional[list] = None, spoken: bool = False,
             answering: Optional[models.StaffNote] = None) -> dict:
    """One member of staff answers the coach, using their tools.

    ``answering`` is a colleague's question on the screen that the coach's
    message answers: the answer is about what that question was about."""
    from backend.services.claude_service import get_client
    from backend.routers.ai_chat import _cacheable_system

    subject = subject_for(db, messages)
    tail = list(system_tail) + [_time_now(), lead_system(role)]
    if answering is not None:
        about = [sw.id for sw in find_mentioned_swimmers(f"{answering.message} {answering.question or ''}", db)] \
            or list(answering.swimmer_ids or [])
        # Whoever the question was about comes last, so they are kept.
        subject.swimmer_ids = ([i for i in subject.swimmer_ids if i not in about] + about)[-4:]
        asker = ROSTER[answering.role].label if answering.role in ROSTER else "A colleague"
        names = [sw.name for sw in db.query(models.Swimmer).filter(models.Swimmer.id.in_(about)).all()] if about else []
        tail.append(
            f"THE COACH IS ANSWERING A QUESTION {asker.upper()} PUT TO THEM ON THE SCREEN:\n"
            f"\"{answering.question}\"\n({asker} had said: {answering.message[:500]})\n"
            + (f"So the coach's message is about {', '.join(names)}, not whoever was discussed before. "
               if names else "Read the coach's message as the answer to that question. ")
            + "Answer about that, and record what the coach has told you if it changes something on file.")
    if role in ROSTER:
        fresh = new_swimmer_lines(db, db.query(models.Swimmer).filter(
            models.Swimmer.id.in_(subject.swimmer_ids)).all()) if subject.swimmer_ids else []
        if fresh:
            tail.append("\n".join(fresh))
    if role in ROSTER:
        own = role_context(role, db, subject)
        if own:
            tail.append(f"YOUR OWN DATA (what you would have in front of you; ids are for your tools only):\n{own}")
    if role in ROSTER:
        from backend.services.jobs import jobs_for_prompt
        mine = jobs_for_prompt(db, role)
        if mine:
            tail.append(mine)
    if spoken:
        tail.append(SPOKEN)
    elif brief:
        tail.append("POOLSIDE: the coach is at the pool. Three sentences at most.")
    if image:
        tail.append(PHOTO)
    if picked:
        tail.append(_PICKED.format(names=", ".join(ROSTER[k].label for k in picked)))
    system = _cacheable_system(system_stable, tail)
    tools = tools_for(role)
    if picked:
        # Nobody the coach didn't tick gets brought in.
        tools = [t for t in tools if t["name"] != "ask_colleague"]
    turn = Turn(db, role, text, thread_id, subject)
    if can_suggest:
        turn.can_suggest = [k for k in can_suggest if k != role]
        tools.append(_suggest_tool(turn.can_suggest))
    loop = _with_image(list(messages), image)
    if loop and loop[-1]["role"] == "assistant":
        loop.append({"role": "user", "content": _JOIN})

    def words(resp) -> str:
        return "\n".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()

    # Talk mode: each sentence goes out as soon as it is written - the words
    # before a look-up ("I'll check...") as well as the answer.
    emit = _live.get()
    sentences = None
    if emit:
        from backend.services.interview_live import Sentences
        sentences = Sentences()
    speaker = role if role in ROSTER else None

    def hear(text: str, end: bool = False) -> None:
        for sentence in sentences.feed(text) + (sentences.flush() if end else []):
            sentence = clean_reply(sentence)
            if sentence:
                emit({"type": "sentence", "text": sentence, "speaker": speaker})

    def ask(operation: str, **kw):
        if not emit:
            return get_client().messages.create(operation=operation, **kw)
        streaming = getattr(get_client().messages, "create_streaming", None)
        if streaming:
            resp = streaming(operation=operation, on_text=hear, **kw)
        else:
            resp = get_client().messages.create(operation=operation, **kw)
            hear(words(resp))
        hear("", end=True)
        return resp

    response = ask(f"staff_meeting_{role}", model=model, effort=effort,
                   max_tokens=max_tokens, system=system, messages=loop, tools=tools)
    done = set()
    said = []   # what they write between look-ups counts as part of the answer

    for _ in range(MAX_ROUNDS):
        if response.stop_reason != "tool_use":
            break
        if words(response):
            said.append(words(response))
        results = []
        for block in [b for b in response.content if b.type == "tool_use"]:
            key = (block.name, json.dumps(block.input, sort_keys=True, default=str))
            output = "Already done; use the earlier result." if key in done else turn.run(block.name, block.input or {})
            done.add(key)
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": output})
        loop += [{"role": "assistant", "content": response.content}, {"role": "user", "content": results}]
        response = ask(f"staff_meeting_{role}_tools", model=model, effort=effort,
                       max_tokens=max_tokens, system=system, messages=loop, tools=tools)
    if response.stop_reason == "tool_use":
        # Out of rounds: answer with what has been found.
        if words(response):
            said.append(words(response))
        loop +=[{"role": "assistant", "content": response.content},
                 {"role": "user", "content": [{"type": "tool_result", "tool_use_id": b.id,
                                               "content": "No more look-ups this time; answer now."}
                                              for b in response.content if b.type == "tool_use"]}]
        response = ask(f"staff_meeting_{role}_final", model=model, effort=effort,
                       max_tokens=max_tokens, system=system, messages=loop, tools=tools,
                       tool_choice={"type": "none"})
    reply = clean_reply("\n\n".join(part for part in [*said, words(response)] if part))
    if not reply:
        reply = ("I've put that up for you." if turn.notes else "Here it is." if turn.panels
                 else "Sorry, I didn't get an answer together - say it another way?")
    correction = unbacked_claim(reply, role, turn.notes)
    if correction:
        reply = f"{reply}\n\n{correction}"
        if emit:
            emit({"type": "sentence", "text": correction, "speaker": speaker})
    if turn.extra:
        reply = reply + "\n\n" + "\n\n".join(turn.extra)
    return {
        "reply": reply,
        "speaker": role if role in ROSTER else None,
        "links": turn.links + ([turn.suggestion] if turn.suggestion else []),
        "panels": turn.panels,
        "notes": turn.notes,
        "skill_result": turn.skill_result,
        "tools_called": sorted(turn.tools_called),
        "swimmer_ids": subject.swimmer_ids,
    }
