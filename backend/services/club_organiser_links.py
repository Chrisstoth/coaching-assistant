"""Pairing Club Organiser's swimmers with the swimmers here.

Club Organiser knows each swimmer by a number. Before the register can be sent
across, each swimmer here needs the number Club Organiser gave them. The pairing
is suggested from names and only saved when the coach confirms it, the same as
the LaneWatch pairing.

    same name   - the names match once capitals, hyphens and spacing are ignored
    close name  - same first and last name with something extra between (a
                  middle name), or a one or two letter slip. Never ticked for
                  the coach: they decide.

Only the number and the name it carried are kept. Nothing else is read from the
page or stored.
"""

from __future__ import annotations

import re
from typing import Optional

from rapidfuzz import fuzz
from sqlalchemy.orm import Session as DBSession

from backend import models

CLOSE_RATIO = 90  # a slip of a letter or two in an otherwise identical name


class LinkError(Exception):
    pass


def norm(name: Optional[str]) -> str:
    """Letters and single spaces only, lower case: 'Pia - Marlowe  QUENT' == 'pia marlowe quent'."""
    return " ".join(re.sub(r"[^a-z]+", " ", (name or "").lower()).split())


def _close(a: str, b: str) -> bool:
    ta, tb = a.split(), b.split()
    if not ta or not tb:
        return False
    if len(ta) > 1 and len(tb) > 1 and ta[0] == tb[0] and ta[-1] == tb[-1]:
        return True
    return fuzz.ratio(a, b) >= CLOSE_RATIO


def match(roster: list[dict], swimmers: list[dict]) -> tuple[list[dict], list[dict]]:
    """Suggested pairs, and the Club Organiser people nobody here matches.

    `roster` is [{"id", "name"}], `swimmers` is [{"id", "name"}] (those still free).
    A name that two people share on either side is never suggested: the coach picks.
    """
    by_name: dict[str, list[dict]] = {}
    for s in swimmers:
        by_name.setdefault(norm(s["name"]), []).append(s)
    roster_names: dict[str, int] = {}
    for r in roster:
        roster_names[norm(r["name"])] = roster_names.get(norm(r["name"]), 0) + 1

    suggestions: list[dict] = []
    used: set[int] = set()
    waiting: list[dict] = []
    for r in roster:
        key = norm(r["name"])
        found = by_name.get(key, [])
        if key and len(found) == 1 and roster_names[key] == 1 and found[0]["id"] not in used:
            used.add(found[0]["id"])
            suggestions.append(_pair(r, found[0], "same name"))
        else:
            waiting.append(r)

    unmatched: list[dict] = []
    for r in waiting:
        key = norm(r["name"])
        candidates = [
            s for s in swimmers
            if s["id"] not in used and _close(key, norm(s["name"]))
        ]
        # one candidate only: two equally close swimmers is a choice for the coach
        if key and len(candidates) == 1 and roster_names[key] == 1:
            used.add(candidates[0]["id"])
            suggestions.append(_pair(r, candidates[0], "close name"))
        else:
            unmatched.append({"co_user_id": r["id"], "co_name": r["name"]})
    return suggestions, unmatched


def _pair(r: dict, s: dict, confidence: str) -> dict:
    return {
        "swimmer_id": s["id"], "swimmer_name": s["name"],
        "co_user_id": r["id"], "co_name": r["name"], "confidence": confidence,
    }


def current_links(db: DBSession, on_sheet: Optional[set] = None) -> list[dict]:
    rows = db.query(models.ClubOrganiserLink).all()
    return [
        {
            "swimmer_id": link.swimmer_id,
            "swimmer_name": link.swimmer.name if link.swimmer else None,
            "co_user_id": link.co_user_id,
            "co_name": link.co_name,
            # None when the sheet has not been read this time
            "on_sheet": None if on_sheet is None else link.co_user_id in on_sheet,
        }
        for link in sorted(rows, key=lambda l: (l.swimmer.name if l.swimmer else "").lower())
    ]


def suggest(db: DBSession, roster: list[dict]) -> dict:
    """Current pairs, suggested ones, and who is left over on each side."""
    on_sheet = {r["id"] for r in roster}
    links = db.query(models.ClubOrganiserLink).all()
    linked_swimmers = {l.swimmer_id for l in links}
    linked_numbers = {l.co_user_id for l in links}
    squad = db.query(models.Swimmer).filter(models.Swimmer.active.is_(True)).order_by(models.Swimmer.name).all()
    free = [{"id": s.id, "name": s.name, "squad": s.squad} for s in squad if s.id not in linked_swimmers]
    waiting = [r for r in roster if r["id"] not in linked_numbers]

    suggestions, unmatched = match(waiting, [{"id": s["id"], "name": s["name"]} for s in free])
    suggested = {s["swimmer_id"] for s in suggestions}
    return {
        "links": current_links(db, on_sheet),
        "suggestions": suggestions,
        "unmatched": unmatched,
        "free_swimmers": [s for s in free if s["id"] not in suggested],
    }


def save_links(db: DBSession, pairs: list[dict]) -> int:
    """Pair what the coach confirmed. A number or a swimmer is only ever in one pair."""
    seen_swimmers: set[int] = set()
    seen_numbers: set[str] = set()
    saved = 0
    for pair in pairs:
        swimmer_id = pair.get("swimmer_id")
        number = str(pair.get("co_user_id") or "").strip()
        if not number.isdigit():
            raise LinkError("That is not a Club Organiser swimmer number.")
        if swimmer_id in seen_swimmers or number in seen_numbers:
            raise LinkError("A swimmer, or a Club Organiser number, was chosen twice.")
        swimmer = db.query(models.Swimmer).filter(models.Swimmer.id == swimmer_id).first()
        if not swimmer:
            raise LinkError("Swimmer not found.")
        seen_swimmers.add(swimmer_id)
        seen_numbers.add(number)
        db.query(models.ClubOrganiserLink).filter(
            (models.ClubOrganiserLink.swimmer_id == swimmer.id) | (models.ClubOrganiserLink.co_user_id == number)
        ).delete(synchronize_session=False)
        name = " ".join(str(pair.get("co_name") or "").split())[:120] or None
        db.add(models.ClubOrganiserLink(swimmer_id=swimmer.id, co_user_id=number, co_name=name))
        saved += 1
    db.commit()
    return saved


def unlink(db: DBSession, swimmer_id: int) -> bool:
    count = db.query(models.ClubOrganiserLink).filter(models.ClubOrganiserLink.swimmer_id == swimmer_id).delete()
    db.commit()
    return bool(count)
