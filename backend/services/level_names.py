"""What the coach calls the three levels swimmers are organised in: squad, group (within a squad) and sub group.

Most clubs say squad / group / sub group. Some call their squads "groups", and then a group's splits are "sub groups".
On its own, this app uses the coach's words (Settings > Club). Linked to a club hub, it uses the club's: leadership
sets them in the hub, and every read of the hub brings them in (club_hub.bring_in). The coach can't change them here
then, so both apps say the same thing.

The words are stored singular, as written ("Squad"); words() makes the plural and lower-case forms.
"""

from __future__ import annotations

import re
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models

DEFAULTS = {"squad": "Squad", "group": "Group", "sub_group": "Sub group"}
LEVELS = ("squad", "group", "sub_group")
LABELS = {"squad": "the top level (squads)", "group": "the level within a squad (groups)",
          "sub_group": "the level within a group (sub groups)"}
MAX_LENGTH = 24
WORD = re.compile(r"[A-Za-z][A-Za-z '\-]*")


class NamesError(ValueError):
    pass


def clean(data) -> dict:
    """The three words, checked: letters, spaces, hyphens; each different from the others."""
    out = {}
    for level in LEVELS:
        word = re.sub(r"\s+", " ", str((data or {}).get(level) or "")).strip()
        if not word:
            raise NamesError(f"Give a name for {LABELS[level]}.")
        if len(word) > MAX_LENGTH or not WORD.fullmatch(word):
            raise NamesError(f'"{word}" won\'t work as a name. Use letters, spaces or hyphens, up to {MAX_LENGTH} characters.')
        out[level] = word[0].upper() + word[1:]
    if len({out[level].casefold() for level in LEVELS}) != len(LEVELS):
        raise NamesError("Each level needs a different name.")
    return out


def _valid(value) -> Optional[dict]:
    try:
        return clean(value) if isinstance(value, dict) else None
    except NamesError:
        return None


def _row(db: DBSession) -> Optional[models.SessionPresentationSettings]:
    return db.query(models.SessionPresentationSettings).first()


def _ensure_row(db: DBSession) -> models.SessionPresentationSettings:
    row = _row(db)
    if not row:
        from backend.services.terminology import DEFAULT_LEVELS
        row = models.SessionPresentationSettings(id=1, terminology_name="LaneWatch energy zones", terminology_levels=DEFAULT_LEVELS)
        db.add(row)
    return row


def current(db: DBSession) -> tuple[dict, bool]:
    """The words in use, and whether they come from the club hub."""
    from backend.services import club_hub          # club_hub imports this module
    row = _row(db)
    hub = _valid(row.hub_level_names) if row else None
    if hub and club_hub.in_use(db):
        return hub, True
    return (_valid(row.level_names) if row else None) or dict(DEFAULTS), False


def save(db: DBSession, data) -> dict:
    names, from_hub = current(db)
    if from_hub:
        raise NamesError("These names come from the club hub. Leadership can change them in the hub's Settings.")
    names = clean(data)
    row = _ensure_row(db)
    row.level_names = None if names == DEFAULTS else names
    db.commit()
    return names


def take_from_hub(db: DBSession, value) -> None:
    """Keep the hub's words from its latest read. A hub too old to send them leaves things as they are."""
    names = _valid(value)
    if not names:
        return
    row = _ensure_row(db)
    if row.hub_level_names != names:
        row.hub_level_names = names
        db.commit()


def plural(word: str) -> str:
    return word + ("es" if re.search(r"(s|x|z|ch|sh)$", word, re.I) else "s")


def words(names: dict) -> dict:
    """Every form the pages and the staff need: squad, squads, Squad, Squads, and the same for group and sub_group."""
    out = {}
    for level in LEVELS:
        word = names.get(level) or DEFAULTS[level]
        out[level] = word.lower()
        out[level + "s"] = plural(word).lower()
        out[level.capitalize()] = word
        out[level.capitalize() + "s"] = plural(word)
    return out


def staff_note(db: DBSession) -> str:
    """One line for the AI staff, only when the club's words differ from squad / group / sub group."""
    names, _ = current(db)
    if names == DEFAULTS:
        return ""
    w = words(names)
    return (f"This club calls its squads \"{w['squads']}\", the groups within a squad \"{w['groups']}\" and the groups "
            f"within those \"{w['sub_groups']}\". Use those words with the coach; the data still says squad / group / sub group.")
