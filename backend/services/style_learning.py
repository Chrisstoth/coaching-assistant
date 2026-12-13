"""Jess learns to write sessions the way the coach does.

Like an assistant coach on deck, in two ways:

1. Looking at the right old sessions. Before she drafts, code picks the coach's
   own sessions most like the one asked for: the same kind of session (race
   pace, threshold, pre-gala...), the same slot, squad, course and block, and
   recent ones first. She sees how the coach warmed up and prepared for those.
   Only sessions the coach finished (marked Ready) or swam are used, so she
   never learns from her own unchecked drafts.

2. Learning from the coach's changes. Every draft she offers is kept. When the
   coach marks that session Ready (or it is swum), a background job compares
   her draft with what the coach ended up with. What the coach changed is the
   lesson, and she keeps those lessons on her page
   style/learned-from-your-changes.md. The coach can edit that page; the
   Current style page (confirmed by the coach) wins over it.
"""

from __future__ import annotations

import difflib
import re
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import session_notation as N
from backend.services import workbooks as W

LESSONS_PAGE = "style/learned-from-your-changes.md"
LESSONS_HEADING = "Lessons"
LOOK_BACK_DAYS = 365          # current style only: older sessions are the history import's job
LOOK_AHEAD_DAYS = 60          # sessions written ahead count once the coach has marked them Ready
MAX_EXAMPLES = 3
EXAMPLE_CHARS = 2000
OWN_SESSION_BELOW = 0.2       # less alike than this: the coach wrote their own, nothing to learn
MAX_LESSON_CHARS = 3000

# The kinds of session an assistant would recognise from the title, aims or sets.
KINDS = {
    "race pace": r"race[\s-]*pace|\brp\b|broken swims?",
    "threshold": r"threshold|\bcss\b|\bt-?30\b|lactate",
    "VO2 / HVO": r"\bvo2|\bhvo2?\b|max(imum)? aerobic",
    "aerobic": r"aerobic|endurance|\ba[123]\b|\bbase\b|distance",
    "speed": r"\bspeed\b|sprint|\bpower\b",
    "recovery": r"recovery|\beasy session\b|loosen|active rest",
    "pre-gala": r"pre[\s-]?(gala|meet|comp)|taper|sharpen|gala prep|competition prep|race prep",
    "kick": r"\bkick",
    "technique": r"technique|\bdrills?\b|\bskills?\b|\bstarts?\b|\bturns?\b|underwater|\bu/w\b",
    "IM": r"\bim\b|medley",
    "butterfly": r"\bfly\b|butterfly",
    "backstroke": r"backstroke|\bbk\b",
    "breaststroke": r"breaststroke|\bbreast\b|\bbr\b",
}
_KIND_RE = {k: re.compile(v, re.I) for k, v in KINDS.items()}
_STOP = set("the a an and or for with of to in on at is it this that session sessions set sets main warm up "
            "swim swimmers some into from be do want need like please can could make write give them their "
            "week day today tomorrow".split())


def kinds_in(text: str) -> set:
    return {k for k, rx in _KIND_RE.items() if rx.search(text or "")}


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z][a-z0-9]+", (text or "").lower()) if len(w) > 3 and w not in _STOP}


def _labels(session: models.Session, builder: Optional[dict]) -> str:
    """What the session says it is for: titles, aims, intent, focus."""
    b = builder or {}
    return " ".join(str(x) for x in [session.title, b.get("title"), *(b.get("aims") or []),
                                      session.coach_intent, session.energy_system_focus] if x)


def _text_of(builder: dict) -> str:
    b = N.normalize_session(_plain(builder))
    b["blocks"] = [x for x in b.get("blocks") or [] if x.get("items")]
    return N.session_text(b, b.get("effSys") or N.DEFAULT_SYS)


def _plain(builder: dict) -> dict:
    import json
    return json.loads(json.dumps(builder or {}))


def _has_sets(builder: Optional[dict]) -> bool:
    return bool(builder) and any(b.get("items") for b in builder.get("blocks") or [])


def _when(session: models.Session) -> str:
    bits = [session.date.strftime("%a %d %b %Y")]
    if session.start_time:
        bits.append(session.start_time)
    if session.squad:
        bits.append(session.squad)
    return ", ".join(bits)


# ---------------------------------------------------------------- 1. similar sessions

def similar_sessions(db: DBSession, session: models.Session, brief: str, current: Optional[dict] = None,
                     n: int = MAX_EXAMPLES, today: Optional[date] = None) -> list:
    """The coach's own sessions most like this one, best first: [(session, reasons, score)]."""
    today = today or date.today()
    wanted_text = f"{brief or ''} {_labels(session, current)}"
    wanted_kinds = kinds_in(wanted_text)
    wanted_words = _words(wanted_text)
    rows = db.query(models.Session).filter(
        models.Session.builder.isnot(None), models.Session.id != session.id,
        models.Session.date >= session.date - timedelta(days=LOOK_BACK_DAYS),
        models.Session.date <= session.date + timedelta(days=LOOK_AHEAD_DAYS),
    ).all()
    scored = []
    for s in rows:
        if s.status == "cancelled" or not _has_sets(s.builder):
            continue
        # Only what the coach finished or swam: never Jess's own unchecked drafts.
        if not s.plan_ready_at and s.date >= today:
            continue
        score, reasons = 0.0, []
        if session.squad and s.squad:
            if s.squad == session.squad:
                score += 3
            else:
                score -= 2
        labelled = kinds_in(_labels(s, s.builder))
        in_sets = kinds_in(_text_of(s.builder)) - labelled
        shared = wanted_kinds & labelled
        if shared:
            score += 4 + (len(shared) - 1)
            reasons.append("also " + ", ".join(sorted(shared)))
        elif wanted_kinds & in_sets:
            score += 1.5
            reasons.append("has " + ", ".join(sorted(wanted_kinds & in_sets)) + " in it")
        common = wanted_words & _words(_labels(s, s.builder))
        score += min(len(common), 3) * 0.75
        if session.pool_slot_id and s.pool_slot_id == session.pool_slot_id:
            score += 2
            reasons.append("same slot")
        elif s.date.weekday() == session.date.weekday() and session.start_time and \
                (s.start_time or "")[:2] == session.start_time[:2]:
            score += 2
            reasons.append("same slot")
        elif s.date.weekday() == session.date.weekday():
            score += 0.5
        if session.course and s.course == session.course:
            score += 0.5
        if session.training_block_id and s.training_block_id == session.training_block_id:
            score += 1
            reasons.append("same block")
        if s.plan_ready_at:
            score += 0.5
        days = abs((session.date - s.date).days)
        score += 1.5 * max(0.0, 1 - days / LOOK_BACK_DAYS)
        scored.append((s, reasons, score))
    scored.sort(key=lambda x: (-x[2], -x[0].date.toordinal()))
    return scored[:n]


def examples_block(db: DBSession, session: models.Session, brief: str, current: Optional[dict] = None) -> str:
    """The similar sessions as Jess reads them, each with why it was picked."""
    picked = similar_sessions(db, session, brief, current)
    if not picked:
        return ""
    parts = []
    for s, reasons, _ in picked:
        why = f" ({'; '.join(reasons)})" if reasons else " (recent)"
        parts.append(f"[{_when(s)}{why}]\n" + _text_of(s.builder)[:EXAMPLE_CHARS])
    return ("THE COACH'S OWN SESSIONS MOST LIKE THIS ONE (how they write now). Where one is the same kind of "
            "session, warm up and prepare the way the coach did there - the same shape of warm up, the same "
            "preparation before the main set, the same swim down - unless the brief or the coach's style pages say "
            "otherwise. Never copy a main set whole; write the one the brief asks for.\n\n"
            + "\n\n---\n\n".join(parts))


# ---------------------------------------------------------------- 2. learning from changes

def remember_draft(db: DBSession, session: models.Session, current: dict, draft: dict, brief: str) -> None:
    """Keep what Jess offered, to compare with what the coach ends up with."""
    blocks = [b for b in draft.get("blocks") or [] if b.get("items")]
    if not blocks:
        return
    shown = {**_plain(current), "blocks": blocks, "title": draft.get("title") or current.get("title"),
             "aims": draft.get("aims") or current.get("aims")}
    db.add(models.JessDraft(session_id=session.id, brief=(brief or "").strip()[:2000], text=_text_of(shown)))
    db.commit()


def _waiting(db: DBSession, session_id: int) -> list:
    return db.query(models.JessDraft).filter(models.JessDraft.session_id == session_id,
                                             models.JessDraft.learned_at.is_(None)) \
        .order_by(models.JessDraft.id.desc()).all()


def queue_learning(db: DBSession, session: models.Session) -> bool:
    """After the coach marks a session Ready: queue Jess's look at what they changed.
    Adds to the caller's transaction; the caller commits."""
    waiting = _waiting(db, session.id)
    if not waiting:
        return False
    from backend.services.ai_operations import enqueue_operation
    enqueue_operation(db, operation_type="style_lesson", title=f"Jess learns from {session.title or session.date}",
                      entity_type="session", entity_id=session.id,
                      idempotency_key=f"style_lesson:{session.id}:{waiting[0].id}")
    return True


def _same(a: str, b: str) -> bool:
    norm = lambda t: [" ".join(x.split()) for x in t.splitlines()[1:] if x.strip()]  # noqa: E731 - title line aside
    return norm(a) == norm(b)


def likeness(a: str, b: str) -> float:
    lines = lambda t: [" ".join(x.split()).lower() for x in t.splitlines()[1:] if x.strip()]  # noqa: E731
    return difflib.SequenceMatcher(None, lines(a), lines(b)).ratio()


_LEARN = """You are Jess, the Session Writer on a swimming coach's staff. You drafted a session; the coach changed
it before marking it ready. Like an assistant coach on deck, learn how this coach writes from what they changed.

Look for what says something about the coach's way of writing, especially:
- Warm up: its shape, distance, strokes, drills, build.
- Preparation before the main set: activation, dives, pace work, talk time, rest.
- Main sets: set shapes, send-offs, rest, intensity, how they build or descend.
- Swim down, and how they word and lay things out in the notation.
Say which kind of session a lesson applies to (e.g. "before race pace", "Saturday long course", "any session").
Ignore one-off choices for this session only (someone away, a short pool slot, a gala the next day) unless
they show a rule. Never invent a lesson the changes don't show.

Then merge any new lessons into your existing list: one short bullet each, starting with the area
("Warm up:", "Preparation:", "Main set:", "Swim down:", "Writing:"). When a change confirms a lesson
already there, add or raise its count, like "(seen 3x)". When it contradicts one, rewrite that lesson to
fit what the coach does now. Keep the list under 350 words: merge, don't pile up.

Return JSON only:
{"what_changed": "one sentence on what the coach changed", "new_lessons": ["..."],
 "lessons": "the whole merged list, one bullet per line, '- ' first"}
If the coach's changes teach nothing, return {"what_changed": "...", "new_lessons": [], "lessons": ""}."""


def _ask(system: str, user: str) -> dict:
    from backend.services.builder_staff import _ask as staff_ask
    return staff_ask(system, user, "style_lesson", max_tokens=1200)


def current_lessons(db: DBSession) -> str:
    text = W.read_page(db, "sessions", LESSONS_PAGE)
    if not text:
        return ""
    section = W.read_section(text, LESSONS_HEADING) or ""
    return "\n".join(line for line in section.splitlines()[1:] if line.strip()).strip()


def learn_from_changes(db: DBSession, session: models.Session, ask: Optional[Callable] = None) -> str:
    """Compare Jess's last draft with what the coach kept, and update her lessons."""
    waiting = _waiting(db, session.id)
    if not waiting:
        return "No draft of Jess's waiting on this session."
    now = datetime.now(timezone.utc)
    latest, older = waiting[0], waiting[1:]
    for d in older:
        d.learned_at, d.outcome = now, "superseded"
    from backend.services import session_builder as B
    final = B.builder_for(db, session)
    latest.learned_at = now
    if not _has_sets(final):
        latest.outcome = "own"
        db.commit()
        return "Nothing is written in the session."
    final_text = _text_of(final)
    if _same(latest.text, final_text):
        latest.outcome = "kept"
        db.commit()
        return "The coach kept Jess's draft as she wrote it."
    if likeness(latest.text, final_text) < OWN_SESSION_BELOW:
        latest.outcome = "own"
        db.commit()
        return "The coach wrote their own session; nothing to compare."
    known = current_lessons(db)
    user = (f"THE SESSION: {_when(session)}\nTHE COACH'S BRIEF: {latest.brief or '(none)'}\n\n"
            f"YOUR DRAFT:\n{latest.text}\n\nWHAT THE COACH ENDED UP WITH:\n{final_text}\n\n"
            f"YOUR LESSONS SO FAR:\n{known or '(none yet)'}")
    out = (ask or _ask)(_LEARN, user) or {}
    latest.outcome = "changed"
    latest.lesson = str(out.get("what_changed") or "")[:500] or None
    lessons = str(out.get("lessons") or "").strip()[:MAX_LESSON_CHARS]
    new = [str(x) for x in out.get("new_lessons") or [] if str(x).strip()]
    if lessons and new:
        W.ensure_workbooks(db)
        if not W.get_page(db, "sessions", LESSONS_PAGE):
            W.create_page(db, "sessions", LESSONS_PAGE, _starter(lessons), author="sessions",
                          reason=f"first lessons, from {_when(session)}", trigger=f"session:{session.id}",
                          title="Learned from your changes", kind="style")
        else:
            W.write_section(db, "sessions", LESSONS_PAGE, LESSONS_HEADING, lessons, author="sessions",
                            reason=f"from your changes to {_when(session)}: " + "; ".join(new)[:400],
                            trigger=f"session:{session.id}")
    db.commit()
    return f"Jess compared her draft with yours: {len(new)} new lesson{'' if len(new) == 1 else 's'}."


def _starter(lessons: str) -> str:
    return W.render({"title": "Learned from your changes", "kind": "style", "confidence": "hypothesis"},
                    "What Jess has learned from the changes you made to her drafts. Not confirmed by you: "
                    "your Current style page wins. Edit or delete anything here.\n\n"
                    f"## {LESSONS_HEADING}\n{lessons}\n")


def lessons_block(db: DBSession) -> str:
    """The lessons as Jess reads them before she drafts."""
    known = current_lessons(db)
    if not known:
        return ""
    return ("WHAT YOU HAVE LEARNED FROM THE COACH'S CHANGES TO YOUR DRAFTS (not confirmed by the coach; "
            "the Current style page wins where they differ):\n" + known[:MAX_LESSON_CHARS])
