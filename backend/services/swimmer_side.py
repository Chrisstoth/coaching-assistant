"""The swimmer side's rules, kept in one place (docs/design/swimmer-view.md).

The pilot is for swimmers aged 18 and over, with no AI and nothing to pay for.
Everything a swimmer is sent is built from an allow-list here, so a field added
to a coach-side model stays hidden from swimmers until it is added on purpose.
"""
import copy
import hashlib
import hmac
import os
import re
import secrets
from datetime import date
from typing import Optional

from backend import models
from backend.services import session_notation as N
from backend.services import terms

MIN_AGE = 18
RULES_VERSION = terms.VERSION      # the terms everyone agrees to: services/terms.py
MAX_FAILED_PINS = 5
TEXT_LIMIT = 280
LABEL_LIMIT = 120


def pilot_enabled() -> bool:
    """The swimmer side stays off until SWIMMER_VIEW_PILOT is switched on for the server."""
    return os.getenv("SWIMMER_VIEW_PILOT", "").strip().lower() in {"1", "true", "on", "yes"}


def age_on(dob: Optional[date], day: date) -> Optional[int]:
    if not dob:
        return None
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


def eligibility(swimmer: models.Swimmer, today: Optional[date] = None) -> tuple:
    """(allowed, reason) for giving this swimmer a sign-in in the pilot."""
    today = today or date.today()
    if not swimmer.active or (swimmer.status or "active") not in {"active", "injury", "sabbatical"}:
        return False, "Only current swimmers can have a sign-in."
    age = age_on(swimmer.dob, today)
    if age is None:
        return False, "Add their date of birth first: the pilot is for swimmers aged 18 and over."
    if age < MIN_AGE:
        return False, f"The pilot is for swimmers aged {MIN_AGE} and over."
    return True, None


# ---- invite links and PINs

def new_invite() -> tuple:
    """A fresh invite: the secret for the link (shown once) and the hash that is kept."""
    raw = secrets.token_urlsafe(24)
    return raw, invite_hash(raw)


def invite_hash(raw: str) -> str:
    return hashlib.sha256(str(raw or "").encode("utf-8")).hexdigest()


def pin_problem(pin: str) -> Optional[str]:
    pin = str(pin or "")
    if not re.fullmatch(r"\d{4,6}", pin):
        return "Your PIN needs 4 to 6 numbers."
    if len(set(pin)) == 1 or pin in "0123456789" or pin in "9876543210":
        return "Pick a PIN that's harder to guess than that."
    return None


def hash_pin(pin: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt), 120_000).hex()
    return f"pbkdf2${salt}${digest}"


def check_pin(pin: str, stored: Optional[str]) -> bool:
    try:
        _, salt, digest = str(stored or "").split("$")
    except ValueError:
        return False
    got = hashlib.pbkdf2_hmac("sha256", str(pin or "").encode("utf-8"), bytes.fromhex(salt), 120_000).hex()
    return hmac.compare_digest(got, digest)


# ---- the message check: free text that reads like a message is held back.
# The pilot has no AI, so this is a plain rule check; the AI check replaces it later.

_CHECKS = (
    ("a phone number", re.compile(r"(?:\+?\d[\s\-()]*){10,}")),
    ("an email address", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
    ("a link", re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|co\.uk|uk|net|org|io|me|app|ly)\b", re.I)),
    ("a social handle", re.compile(r"(?<![\w.])@[A-Za-z0-9_.]{2,}")),
    ("a messaging app", re.compile(r"\b(?:snap(?:chat)?|insta(?:gram)?|whats\s?app|tik\s?tok|telegram|discord|signal app|facebook|messenger|kik)\b", re.I)),
    ("a request to get in touch", re.compile(
        r"\b(?:message|text|call|ring|phone|dm|pm|email|contact|add|follow)\s+me\b"
        r"|\bmy (?:number|mobile|phone|email|snap|insta)\b"
        r"|\b(?:meet|see) me (?:after|outside|later|alone)\b"
        r"|\b(?:just )?between (?:you and me|us)\b|\bdon'?t tell\b|\bour secret\b", re.I)),
)


def message_check(text: str) -> list:
    """Why this text reads like a message, if it does: an empty list means it's fine."""
    text = str(text or "")
    return [why for why, rx in _CHECKS if rx.search(text)]


def hold_if_needed(db, text: str, where: str, swimmer_id: int, access_id: Optional[int]) -> list:
    reasons = message_check(text)
    if reasons:
        db.add(models.BorderLog(swimmer_id=swimmer_id, access_id=access_id, where=where, text=text, reasons=reasons))
    return reasons


# ---- sessions

def audience_allows(session: models.Session, swimmer_id: int) -> bool:
    """One-swimmer and picked-swimmer sessions are only for those picked. Everyone
    sees the squad's other sessions that day, all groups (openness)."""
    aud = session.audience or {}
    if aud.get("kind") == "swimmer" or session.extra_session:
        return swimmer_id in [int(x) for x in (aud.get("swimmer_ids") or []) if str(x).isdigit()]
    return True


def session_visible(session: models.Session, swimmer: models.Swimmer, today: date) -> bool:
    """Squad sessions marked Ready, or already swum."""
    if session.squad and swimmer.squad and session.squad != swimmer.squad:
        return False
    if not audience_allows(session, swimmer.id):
        return False
    return bool(session.plan_ready_at) or session.date < today


def _sets(value):
    """Typed or imported sets: the lines, and an import's parsed rows."""
    if isinstance(value, dict):
        kept = {k: value[k] for k in ("raw", "items") if value.get(k)}
        return kept or None
    return value


def builder_sets(builder: Optional[dict]) -> dict:
    """A Session Builder session's sets for each group, as lines the sheet reads. Only
    the set blocks: the aims (the coach's intent) and notes blocks are left off."""
    if not isinstance(builder, dict):
        return {}
    try:
        b = N.normalize_session(copy.deepcopy(builder))
        system = b.get("effSys") or N.DEFAULT_SYS
        out = {}
        for number, g in enumerate(N.session_groups(b), start=1):
            gid = g.get("id")
            part = N.session_for_group(b, gid) if gid is not None else b
            lines = []
            for block in part.get("blocks") or []:
                if block.get("kind") == "notes":
                    continue
                if lines:
                    lines.append("")
                lines.append({"heading": (block.get("name") or "Set").strip()})
                lines.extend(N.items_to_text(block.get("items"), 0, system))
            out[number] = lines
        return out
    except Exception:  # noqa: BLE001 - an odd builder session shows its zone totals rather than failing
        return {}


PDF_GROUP_KEYS = ("id", "name", "color", "colour")
PDF_SESSION_KEYS = ("title", "date", "start", "end", "slot", "venue", "coach", "effSys", "weekKey")


def pdf_builder(builder: dict) -> dict:
    """A builder session exactly as the coach's PDF prints it (aims, notes and all:
    the same sheet that goes up on the poolside board), less only who is in each
    group, which the PDF never prints anyway."""
    b = copy.deepcopy(builder or {})
    out = {k: b[k] for k in PDF_SESSION_KEYS if k in b}
    out["aims"] = [a for a in b.get("aims") or [] if isinstance(a, str)]
    out["groups"] = [{k: g[k] for k in PDF_GROUP_KEYS if k in g} for g in b.get("groups") or [] if isinstance(g, dict)]
    out["blocks"] = [blk for blk in b.get("blocks") or [] if isinstance(blk, dict)]
    return out


def session_sheet(session: models.Session, groups: list) -> dict:
    """The session as the swimmer may see it: the sheet without the coach's intent,
    notes, individual changes for named swimmers, or who is in which group."""
    written = builder_sets(session.builder)
    return {
        "id": session.id,
        "date": str(session.date),
        "start_time": session.start_time,
        "end_time": session.end_time,
        "squad": session.squad,
        "course": session.course,
        "title": session.title,
        "energy_system_focus": session.energy_system_focus,
        "cycle_code": session.cycle_code,
        "status": session.status,
        "ready": bool(session.plan_ready_at),
        "groups": [
            {
                "group_number": g.group_number,
                "description": g.description,
                "sets": {"raw": written[g.group_number]} if g.group_number in written else _sets(g.sets),
                "volume_breakdown": g.volume_breakdown,
                "sub_groups": [
                    {"label": sg.label, "aim": sg.aim, "sets": _sets(sg.sets), "volume_breakdown": sg.volume_breakdown}
                    for sg in (g.sub_groups or [])
                ],
            }
            for g in sorted(groups, key=lambda g: g.group_number)
        ],
    }


def my_group(session: models.Session, groups: list, entry: Optional[models.SessionEntry], swimmer_id: int) -> Optional[int]:
    if entry and (entry.group_done or entry.group_planned):
        return entry.group_done or entry.group_planned
    for g in groups:
        if swimmer_id in (g.target_swimmer_ids or []):
            return g.group_number
        for sg in g.sub_groups or []:
            if swimmer_id in (sg.swimmer_ids or []):
                return g.group_number
    return None
