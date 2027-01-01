"""The club hub (<club code>.lanewatch.app): the club's list of swimmers.

The hub owns who is in the club: name, date of birth, F/M, squad, status (active,
paused, left), Tiref and the Club Organiser pairing. This app pairs each of its
swimmers with the hub's once, confirmed by the coach, and from then on reads
those details from the hub. Coaching notes, profiles and plans never go there.

The hub is reached server to server with a key both servers hold
(BPSC_APP_KEY on both; CLUB_HUB_KEY here is also accepted). Until it is set, nothing is sent.

Pairing suggestions, strongest first:

    same Tiref                    - the Tiref kept here is the hub's ID
    same name and date of birth
    same name                     - one side has no date of birth
    close name, same date of birth - a middle name or a slipped letter
    same name, different date of birth / close name - never ticked: the coach decides

Only the hub's ID and the name it carried are stored for the pairing. Once paired,
the hub's name, date of birth, F/M, squad and status are brought in over the
swimmer's own (bring_in). The hub is read when it matters: when the coach opens
the register, the swimmer list or a swimmer (check, at most every couple of
minutes), after pairing, on request, and once a day in the background as a backstop.
Status here keeps what the hub does not know: a long-term injury, or a visiting
swimmer. A uni / boarding swimmer the hub flags (board) is kept as uni / visiting
(occasional): on the register, not planned for. Paused in the hub is On Sabbatical here; Left takes them off
the squad. Each change is recorded so the coach can see why something moved. The hub's
Club Organiser pairing comes too, so registers sent from here reach the right
person without pairing them again in this app.

It works the other way too: a new swimmer put in one of the coach's squads in
the hub (the squads on the timetable or with a season plan here) is added here
and paired on the next read. If they look like a swimmer here who is not paired
yet, they are left for the coach to pair instead, so nobody is in twice.
"""

from __future__ import annotations

import importlib
import os
import re
import threading
import time
from datetime import date, datetime, timezone
from urllib.parse import quote
from typing import Optional

import httpx
from sqlalchemy.orm import Session as DBSession, object_session

from backend import models
from backend.services import level_names
from backend.services.club_organiser_links import _close, norm

HUB_URL = os.getenv("CLUB_HUB_URL", "https://bast.lanewatch.app").rstrip("/")
# Services that read something else the hub owns, each with a refresh(db), run in the daily backstop too.
LINKED_READS = ("club_hub_meets", "club_hub_qualifying", "club_hub_timetable", "club_hub_results")
COACH_HEADER = "X-LaneWatch-Coach"
TIMEOUT_SECONDS = 60      # the hub is always on, but allow for a restart after a deploy
MIN_KEY_LENGTH = 32
HUB_ID = re.compile(r"^(\d{1,12}|T\d{4,})$")

TICKED = {"same Tiref", "same name and date of birth", "same name"}
SYNC_HOURS = 24          # the backstop; opening the register or the swimmers reads the hub anyway
FRESH_SECONDS = 120     # a check this soon after the last read does not read again
KEEP_CHANGES = 300
# The hub owns these on a paired swimmer; the coach changes them there (name, date of birth and F/M can be sent from here).
HUB_FIELDS = ("name", "dob", "gender", "squad", "status")
_last = {"read_at": None, "error": None}
_reading = threading.Lock()


class HubError(Exception):
    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


def _key() -> str:
    key = (os.getenv("CLUB_HUB_KEY") or os.getenv("BPSC_APP_KEY") or "").strip()
    return key if len(key) >= MIN_KEY_LENGTH else ""


def configured() -> bool:
    return bool(_key())


def _coach() -> str:
    return " ".join(os.getenv("CLUB_HUB_COACH_NAME", "").split())[:80]


def _request(method: str, path: str, body: Optional[dict] = None) -> dict:
    key = _key()
    if not key:
        raise HubError("The club hub is not connected yet: BPSC_APP_KEY is not set on this server.", 503)
    headers = {"Authorization": f"Bearer {key}"}
    if _coach():
        headers[COACH_HEADER] = _coach()
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
            response = client.request(method, f"{HUB_URL}{path}", json=body, headers=headers)
    except httpx.HTTPError:
        raise HubError("Could not reach the club hub. Try again in a minute.", 502)
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code == 401:
        raise HubError("The club hub refused this app's key. Check BPSC_APP_KEY is the same on both servers.", 502)
    if response.status_code == 503:
        raise HubError("The club hub has no app key set yet (BPSC_APP_KEY).", 503)
    if response.status_code >= 400 or not isinstance(data, dict) or not data.get("ok"):
        message = data.get("error") if isinstance(data, dict) else None
        raise HubError(message or "The club hub could not do that.", 400 if response.status_code < 500 else 502)
    return data


def read_swimmers() -> dict:
    """Every swimmer the hub knows, the IDs it has changed ({old: new}) and what the club calls squads and groups."""
    data = _request("GET", "/api/app/swimmers")
    swimmers = [s for s in data.get("swimmers") or [] if isinstance(s, dict) and HUB_ID.match(str(s.get("id") or ""))]
    changes = data.get("id_changes") or {}
    names = data.get("level_names")
    return {"swimmers": swimmers, "id_changes": changes if isinstance(changes, dict) else {},
            "level_names": names if isinstance(names, dict) else None}


# ---------------------------------------------------------------------------
# Following the hub's ID changes (a temporary ID swapped for a Tiref)
# ---------------------------------------------------------------------------

def follow_id_changes(db: DBSession, changes: dict) -> int:
    moved = 0
    for link in db.query(models.ClubHubLink).all():
        new = link.hub_id
        seen = set()
        while new in changes and new not in seen:   # T0001 -> T0004 -> 1234567, and never loop
            seen.add(new)
            new = str(changes[new])
        if new != link.hub_id and HUB_ID.match(new):
            taken = db.query(models.ClubHubLink).filter(models.ClubHubLink.hub_id == new).first()
            if taken is None:
                link.hub_id = new
                moved += 1
    if moved:
        db.commit()
    return moved


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

def _dob(value) -> str:
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "")[:10]


def _tiref(value) -> str:
    text = str(value or "").strip()
    return text if text.isdigit() else ""


def match(hub: list[dict], swimmers: list[dict]) -> tuple[list[dict], list[dict]]:
    """Suggested pairs, and the swimmers here nothing was suggested for.

    `hub` is the hub's swimmers still free, `swimmers` is [{"id", "name", "dob", "tiref"}] still free.
    A name that two people share on either side is never suggested by name: the coach picks.
    """
    hub_by_id = {str(h["id"]): h for h in hub}
    hub_names: dict[str, list[dict]] = {}
    for h in hub:
        hub_names.setdefault(norm(h.get("name")), []).append(h)
    here_names: dict[str, int] = {}
    for s in swimmers:
        here_names[norm(s["name"])] = here_names.get(norm(s["name"]), 0) + 1

    used: set[str] = set()
    suggestions: list[dict] = []
    waiting: list[dict] = []
    for s in swimmers:
        found = hub_by_id.get(_tiref(s.get("tiref")))
        if found and str(found["id"]) not in used:
            used.add(str(found["id"]))
            suggestions.append(_pair(s, found, "same Tiref"))
        else:
            waiting.append(s)

    left: list[dict] = []
    for s in waiting:
        key = norm(s["name"])
        found = [h for h in hub_names.get(key, []) if str(h["id"]) not in used]
        if key and len(found) == 1 and len(hub_names.get(key, [])) == 1 and here_names[key] == 1:
            h = found[0]
            mine, theirs = _dob(s.get("dob")), _dob(h.get("dob"))
            if mine and theirs:
                confidence = "same name and date of birth" if mine == theirs else "same name, different date of birth"
            else:
                confidence = "same name"
            used.add(str(h["id"]))
            suggestions.append(_pair(s, h, confidence))
        else:
            left.append(s)

    unmatched: list[dict] = []
    for s in left:
        key = norm(s["name"])
        mine = _dob(s.get("dob"))
        candidates = [h for h in hub if str(h["id"]) not in used and key and _close(key, norm(h.get("name")))]
        if mine and len(candidates) > 1:
            same_day = [h for h in candidates if _dob(h.get("dob")) == mine]
            if len(same_day) == 1:
                candidates = same_day
        if len(candidates) == 1 and here_names.get(key) == 1:
            h = candidates[0]
            same_day = bool(mine) and _dob(h.get("dob")) == mine
            used.add(str(h["id"]))
            suggestions.append(_pair(s, h, "close name, same date of birth" if same_day else "close name"))
        else:
            unmatched.append({"swimmer_id": s["id"], "swimmer_name": s["name"]})
    return suggestions, unmatched


def _pair(s: dict, h: dict, confidence: str) -> dict:
    return {
        "swimmer_id": s["id"], "swimmer_name": s["name"],
        "hub_id": str(h["id"]), "hub_name": h.get("name"), "hub_squad": h.get("squad") or "",
        "hub_status": h.get("status") or "active", "confidence": confidence,
    }


def current_links(db: DBSession, in_hub: Optional[set] = None) -> list[dict]:
    rows = db.query(models.ClubHubLink).all()
    return [
        {
            "swimmer_id": link.swimmer_id,
            "swimmer_name": link.swimmer.name if link.swimmer else None,
            "hub_id": link.hub_id,
            "hub_name": link.hub_name,
            # None when the hub has not been read this time
            "in_hub": None if in_hub is None else link.hub_id in in_hub,
        }
        for link in sorted(rows, key=lambda l: (l.swimmer.name if l.swimmer else "").lower())
    ]


def suggest(db: DBSession, hub: dict) -> dict:
    """Current pairs, suggested ones, who is left here, and the hub's swimmers still free to pick."""
    follow_id_changes(db, hub["id_changes"])
    hub_swimmers = hub["swimmers"]
    in_hub = {str(h["id"]) for h in hub_swimmers}
    links = db.query(models.ClubHubLink).all()
    linked_swimmers = {l.swimmer_id for l in links}
    linked_ids = {l.hub_id for l in links}
    here = db.query(models.Swimmer).order_by(models.Swimmer.name).all()
    free_here = [
        {"id": s.id, "name": s.name, "dob": s.dob, "tiref": s.swimrankings_id}
        for s in here if s.id not in linked_swimmers and not s.private_swimmer     # private: not the club's
    ]
    free_hub = [h for h in hub_swimmers if str(h["id"]) not in linked_ids]
    suggestions, unmatched = match(free_hub, free_here)
    suggested = {s["hub_id"] for s in suggestions}
    return {
        "hub_url": HUB_URL,
        "links": current_links(db, in_hub),
        "suggestions": suggestions,
        "unmatched": unmatched,
        "free_hub": [
            {"id": str(h["id"]), "name": h.get("name"), "squad": h.get("squad") or "",
             "status": h.get("status") or "active", "dob": h.get("dob")}
            for h in free_hub if str(h["id"]) not in suggested
        ],
    }


class LinkError(Exception):
    pass


def save_links(db: DBSession, pairs: list[dict]) -> int:
    """Pair what the coach confirmed. A hub ID or a swimmer is only ever in one pair.

    Every pair is checked before any is written, so a bad one saves nothing.
    """
    seen_swimmers: set[int] = set()
    seen_ids: set[str] = set()
    checked: list[tuple] = []
    for pair in pairs:
        swimmer_id = pair.get("swimmer_id")
        hub_id = str(pair.get("hub_id") or "").strip()
        if not HUB_ID.match(hub_id):
            raise LinkError("That is not a club hub swimmer ID.")
        if swimmer_id in seen_swimmers or hub_id in seen_ids:
            raise LinkError("A swimmer, or a club hub ID, was chosen twice.")
        swimmer = db.query(models.Swimmer).filter(models.Swimmer.id == swimmer_id).first()
        if not swimmer:
            raise LinkError("Swimmer not found.")
        seen_swimmers.add(swimmer_id)
        seen_ids.add(hub_id)
        name = " ".join(str(pair.get("hub_name") or "").split())[:120] or None
        checked.append((swimmer.id, hub_id, name))
    for swimmer_id, hub_id, name in checked:
        db.query(models.ClubHubLink).filter(
            (models.ClubHubLink.swimmer_id == swimmer_id) | (models.ClubHubLink.hub_id == hub_id)
        ).delete(synchronize_session=False)
        db.flush()
        db.add(models.ClubHubLink(swimmer_id=swimmer_id, hub_id=hub_id, hub_name=name))
        db.query(models.Swimmer).filter(models.Swimmer.id == swimmer_id).update(
            {"private_swimmer": False}, synchronize_session=False)      # paired: a club swimmer now
    db.commit()
    return len(checked)


def unlink(db: DBSession, swimmer_id: int) -> bool:
    count = db.query(models.ClubHubLink).filter(models.ClubHubLink.swimmer_id == swimmer_id).delete()
    db.commit()
    return bool(count)


# ---------------------------------------------------------------------------
# Bringing the hub's details in over paired swimmers
# ---------------------------------------------------------------------------

def profile_url(hub_id: str) -> str:
    return f"{HUB_URL}/#swimmer/{quote(str(hub_id), safe='')}?from=squads"


def link_for(db: DBSession, swimmer_id: int) -> Optional[models.ClubHubLink]:
    return db.query(models.ClubHubLink).filter(models.ClubHubLink.swimmer_id == swimmer_id).first()


def _hub_date(value) -> Optional[date]:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def wanted_from_hub(h: dict, current_status: Optional[str]) -> dict:
    """What a paired swimmer here should look like, given the hub's record."""
    wanted: dict = {}
    name = " ".join(str(h.get("name") or "").split())
    if name:
        wanted["name"] = name
    born = _hub_date(h.get("dob"))
    if born:
        wanted["dob"] = born
    if h.get("gender") in ("F", "M"):
        wanted["gender"] = h["gender"]
    if h.get("squad"):
        wanted["squad"] = str(h["squad"])
    hub_status = h.get("status") or "active"
    wanted["active"] = hub_status != "left"
    if hub_status == "paused":
        wanted["status"] = "sabbatical"
    elif hub_status == "active" and h.get("board") is True and current_status in (None, "active"):
        wanted["status"] = "occasional"    # uni / boarding: sits in the squad, trains with it now and then
    elif hub_status == "active" and current_status == "sabbatical":
        wanted["status"] = "active"        # back from a pause; an injury or uni / visiting is kept
    return wanted


def _made_occasional_by_hub(db: DBSession, swimmer_id: int) -> bool:
    """The last status change the hub made here was to uni / visiting (so the hub, not the coach, put them there)."""
    last = (db.query(models.ClubHubChange)
            .filter(models.ClubHubChange.swimmer_id == swimmer_id, models.ClubHubChange.field == "status")
            .order_by(models.ClubHubChange.id.desc()).first())
    return bool(last and last.new_value == "occasional")


def _text(value) -> Optional[str]:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, date) else str(value)


def bring_in(db: DBSession, hub: dict) -> dict:
    """Copy the hub's details over each paired swimmer and record what changed."""
    follow_id_changes(db, hub["id_changes"])
    by_id = {str(h["id"]): h for h in hub["swimmers"]}
    changed: list[dict] = []
    squads = coach_squads(db)
    for link in db.query(models.ClubHubLink).all():
        h, swimmer = by_id.get(link.hub_id), link.swimmer
        if not h or not swimmer:
            continue
        wanted = wanted_from_hub(h, swimmer.status)
        if (h.get("board") is False and swimmer.status == "occasional" and "status" not in wanted
                and (h.get("status") or "active") == "active" and _made_occasional_by_hub(db, swimmer.id)):
            wanted["status"] = "active"                     # no longer uni / boarding in the hub (one the coach set is kept)
        if swimmer.status == "visitor" and wanted.get("squad") in squads and "status" not in wanted:
            wanted["status"] = "active"                     # moved into the coach's squad in the hub
        elif (swimmer.squad in squads and wanted.get("squad") and wanted["squad"] not in squads
              and swimmer.status in ("active", "occasional") and "status" not in wanted):
            wanted["status"] = "visitor"                    # moved to a squad this app is not for: off the registers, history kept
        if wanted.get("name") and link.hub_name != wanted["name"]:
            link.hub_name = wanted["name"]
        if link.hub_id.isdigit() and not swimmer.swimrankings_id:
            wanted["swimrankings_id"] = link.hub_id          # the Tiref, once the hub has it
        for field, value in wanted.items():
            old = getattr(swimmer, field)
            if old == value:
                continue
            setattr(swimmer, field, value)
            db.add(models.ClubHubChange(swimmer_id=swimmer.id, field=field, old_value=_text(old), new_value=_text(value)))
            changed.append({"swimmer_id": swimmer.id, "swimmer_name": swimmer.name, "field": field,
                            "old": _text(old), "new": _text(value)})
    db.commit()
    changed.extend(take_club_organiser_numbers(db, by_id))
    added, to_pair = add_new_from_hub(db, hub["swimmers"])
    changed.extend(added)
    level_names.take_from_hub(db, hub.get("level_names"))
    _prune(db)
    _last.update(read_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), error=None, read_clock=time.monotonic(),
                 to_pair=to_pair)
    return {"changed": changed, "read_at": _last["read_at"], "to_pair": to_pair}


def coach_squads(db: DBSession) -> set[str]:
    """The squads this app is for: those on the timetable, and those with a season plan."""
    slots = db.query(models.PoolSlot.squad).filter(models.PoolSlot.active.is_(True), models.PoolSlot.squad.isnot(None))
    plans = db.query(models.PlanDoc.squad).filter(models.PlanDoc.key == "plan", models.PlanDoc.squad.isnot(None))
    return {str(squad).strip() for (squad,) in [*slots, *plans] if str(squad or "").strip()}


def add_new_from_hub(db: DBSession, hub_swimmers: list[dict]) -> tuple[list[dict], list[dict]]:
    """Add, and pair, the hub's active swimmers in the coach's squads who are not here yet.

    One who looks like an unpaired swimmer here (same Tiref, or a matching name) is not added:
    they are returned to be paired by the coach, so the same swimmer is never in twice.
    """
    squads = coach_squads(db)
    if not squads:
        return [], []
    linked_ids = {hub_id for (hub_id,) in db.query(models.ClubHubLink.hub_id)}
    linked_swimmers = {sid for (sid,) in db.query(models.ClubHubLink.swimmer_id)}
    new = [h for h in hub_swimmers
           if str(h["id"]) not in linked_ids and (h.get("status") or "active") == "active" and str(h.get("squad") or "") in squads]
    if not new:
        return [], []
    unpaired = [{"id": s.id, "name": s.name, "dob": s.dob, "tiref": s.swimrankings_id}
                for s in db.query(models.Swimmer).all() if s.id not in linked_swimmers]
    suggestions, _ = match(new, unpaired)
    looks_like = {s["hub_id"]: s for s in suggestions}
    added: list[dict] = []
    to_pair: list[dict] = []
    for h in new:
        hub_id = str(h["id"])
        if hub_id in looks_like:
            to_pair.append({"hub_id": hub_id, "hub_name": h.get("name"), "squad": h.get("squad"),
                            "like": looks_like[hub_id]["swimmer_name"]})
            continue
        wanted = wanted_from_hub(h, None)
        if not wanted.get("name"):
            continue
        swimmer = models.Swimmer(
            name=wanted["name"], dob=wanted.get("dob"), gender=wanted.get("gender"), squad=wanted.get("squad"),
            active=True, status=wanted.get("status", "active"), swimrankings_id=hub_id if hub_id.isdigit() else None,
            target_events=[],
        )
        db.add(swimmer)
        db.flush()
        db.add(models.ClubHubLink(swimmer_id=swimmer.id, hub_id=hub_id, hub_name=wanted["name"]))
        db.add(models.ClubHubChange(swimmer_id=swimmer.id, field="added", old_value=None, new_value=swimmer.squad))
        if swimmer.status != "active":
            db.add(models.ClubHubChange(swimmer_id=swimmer.id, field="status", old_value=None, new_value=swimmer.status))
        added.append({"swimmer_id": swimmer.id, "swimmer_name": swimmer.name, "field": "added", "old": None, "new": swimmer.squad})
    db.commit()
    if added:
        added.extend(take_club_organiser_numbers(db, {str(h["id"]): h for h in new}))
    return added, to_pair


def take_club_organiser_numbers(db: DBSession, hub_by_id: dict) -> list[dict]:
    """Each paired swimmer's Club Organiser number, from the hub (both apps use the same Club Organiser club).

    The hub's number wins: it replaces a different one here, and is taken off anyone else here who had it.
    A swimmer the hub has no number for keeps the one paired here.
    """
    changed: list[dict] = []
    numbers_here = {l.swimmer_id: l for l in db.query(models.ClubOrganiserLink).all()}
    for link in db.query(models.ClubHubLink).all():
        h, swimmer = hub_by_id.get(link.hub_id), link.swimmer
        number = str(((h or {}).get("club_organiser") or {}).get("number") or "").strip()
        if not swimmer or not number.isdigit():
            continue
        current = numbers_here.get(swimmer.id)
        if current and current.co_user_id == number:
            continue
        db.query(models.ClubOrganiserLink).filter(
            (models.ClubOrganiserLink.swimmer_id == swimmer.id) | (models.ClubOrganiserLink.co_user_id == number)
        ).delete(synchronize_session=False)
        db.flush()
        db.add(models.ClubOrganiserLink(swimmer_id=swimmer.id, co_user_id=number, co_name=swimmer.name[:120]))
        old = current.co_user_id if current else None
        db.add(models.ClubHubChange(swimmer_id=swimmer.id, field="club_organiser", old_value=old, new_value=number))
        changed.append({"swimmer_id": swimmer.id, "swimmer_name": swimmer.name, "field": "club_organiser", "old": old, "new": number})
        numbers_here = {l.swimmer_id: l for l in db.query(models.ClubOrganiserLink).all()}
    db.commit()
    return changed


def _prune(db: DBSession) -> None:
    keep = [r.id for r in db.query(models.ClubHubChange.id).order_by(models.ClubHubChange.id.desc()).limit(KEEP_CHANGES)]
    if len(keep) == KEEP_CHANGES:
        db.query(models.ClubHubChange).filter(models.ClubHubChange.id < min(keep)).delete(synchronize_session=False)
        db.commit()


def refresh(db: DBSession) -> dict:
    """Read the hub and bring its details in (and what leadership decided on the coach's asks).

    Raises HubError if the hub's swimmers cannot be read.
    """
    try:
        hub = read_swimmers()
    except HubError as exc:
        _last["error"] = str(exc)
        raise
    result = bring_in(db, hub)
    try:
        read_requests(db)
    except HubError:
        pass                                  # the swimmers came in; the asks are read next time
    return result


def check(db: DBSession) -> dict:
    """Read the hub if it matters: set up, someone is paired, and not read in the last couple of minutes.

    Never raises: a page opening carries on with what it has if the hub cannot be read.
    """
    if not configured() or not db.query(models.ClubHubLink.id).first():
        return {"checked": False, "changed": 0}
    clock = _last.get("read_clock")
    if clock is not None and time.monotonic() - clock < FRESH_SECONDS:
        return {"checked": False, "changed": 0}
    if not _reading.acquire(blocking=False):        # another page is already reading it
        return {"checked": False, "changed": 0}
    try:
        _last["read_clock"] = time.monotonic()        # a failing hub is not asked again straight away either
        return {"checked": True, "changed": len(refresh(db)["changed"])}
    except HubError as exc:
        return {"checked": False, "changed": 0, "error": str(exc)}
    finally:
        _reading.release()


def recent_changes(db: DBSession, limit: int = 30) -> list[dict]:
    rows = db.query(models.ClubHubChange).order_by(models.ClubHubChange.id.desc()).limit(limit).all()
    return [
        {"swimmer_id": r.swimmer_id, "swimmer_name": r.swimmer.name if r.swimmer else None, "field": r.field,
         "old": r.old_value, "new": r.new_value, "at": r.changed_at.isoformat() if r.changed_at else None}
        for r in rows
    ]


def last_read() -> dict:
    return {"read_at": _last["read_at"], "error": _last["error"], "to_pair": _last.get("to_pair") or []}


def send_corrections(db: DBSession, swimmer: models.Swimmer, fields: dict) -> list[str]:
    """Send a correction to name, date of birth or F/M to the hub first, for a paired swimmer.

    Returns the fields the hub took; raises HubError if it would not, so nothing is saved here either.
    """
    link = link_for(db, swimmer.id)
    if not link:
        return []
    body: dict = {"id": link.hub_id}
    for field in ("name", "dob", "gender"):
        if field in fields and fields[field] != getattr(swimmer, field):
            value = fields[field]
            if field == "dob":
                if not value:
                    continue
                value = _text(value)
            body[field] = value
    if len(body) == 1:
        return []
    result = _request("POST", "/api/app/swimmer-edit", body)
    if body.get("name"):
        link.hub_name = " ".join(str(body["name"]).split())
    return list(result.get("changed") or [])


async def run_sync_loop() -> None:
    """Once a day (and soon after starting), bring the hub's details in over paired swimmers. Quiet when not set up or nothing is paired."""
    import asyncio
    import logging
    from backend.database import SessionLocal

    log = logging.getLogger(__name__)

    def once() -> None:
        db = SessionLocal()
        try:
            if configured() and db.query(models.ClubHubLink.id).first():
                refresh(db)
                for name in LINKED_READS:          # the other things the hub owns: qualifying times, meets, timetable, results
                    module = importlib.import_module(f"backend.services.{name}")
                    try:
                        module.refresh(db)
                    except HubError as exc:
                        log.warning("Club hub read (%s) failed: %s", name, exc)
        except HubError as exc:
            log.warning("Club hub read failed: %s", exc)
        except Exception:
            db.rollback()
            log.exception("Club hub read failed")
        finally:
            db.close()

    await asyncio.sleep(60)          # let the server finish starting
    while True:
        await asyncio.to_thread(once)
        await asyncio.sleep(SYNC_HOURS * 3600)


# ---------------------------------------------------------------------------
# Adding a swimmer from here: the hub first
# ---------------------------------------------------------------------------

def in_use(db: DBSession) -> bool:
    """The club hub is connected and this app has been paired with it."""
    return configured() and db.query(models.ClubHubLink.id).first() is not None


def hub_copy(row, field: str) -> bool:
    """A copy of the hub's data that the hub still owns: it came from the hub (``field`` holds the hub's key) and
    the link is live. Once unlinked, the copy is the coach's own: nothing is deleted, and nothing is locked."""
    if not getattr(row, field, None):
        return False
    db = object_session(row)
    return db is not None and in_use(db)


def _find(hub_swimmers: list[dict], tiref: str, name: str, born: date) -> Optional[dict]:
    """The hub's record for this person, if they are already in the club: same Tiref, or same name and date of birth."""
    if tiref:
        for h in hub_swimmers:
            if str(h["id"]) == tiref:
                return h
    same = [h for h in hub_swimmers if norm(h.get("name")) == norm(name) and _hub_date(h.get("dob")) == born]
    return same[0] if len(same) == 1 else None


def add_swimmer(db: DBSession, name: str, born: Optional[date], gender: Optional[str], squad: Optional[str],
                tiref: Optional[str]) -> tuple[models.Swimmer, str]:
    """Add a swimmer to the hub first, then here, paired. Returns the swimmer and "added" or "paired".

    Someone already in the club (same Tiref, or same name and date of birth) is not added
    to the hub again: they are paired, with the hub's details. Nothing is saved here if the
    hub says no.
    """
    name = " ".join(str(name or "").split())
    tiref = str(tiref or "").strip()
    if not name:
        raise HubError("Enter their name.", 400)
    if not born:
        raise HubError("Enter their date of birth: the club hub needs it.", 400)
    if gender not in ("F", "M"):
        raise HubError("Choose F or M: the club hub needs it.", 400)
    if not squad:
        raise HubError("Choose their squad: the club hub needs it.", 400)
    if tiref and not tiref.isdigit():
        raise HubError("A Tiref is numbers only. Leave it empty if they do not have one yet.", 400)

    hub = read_swimmers()
    follow_id_changes(db, hub["id_changes"])
    found = _find(hub["swimmers"], tiref, name, born)
    if found:
        hub_id = str(found["id"])
        link = db.query(models.ClubHubLink).filter(models.ClubHubLink.hub_id == hub_id).first()
        if link:
            here = link.swimmer.name if link.swimmer else "another swimmer"
            raise HubError(f"They are already here, as {here}.", 409)
        wanted = wanted_from_hub(found, None)
        how = "paired"
    else:
        body = {"name": name, "dob": born.isoformat(), "gender": gender, "squad": squad}
        body.update({"id": tiref} if tiref else {"no_tiref": True})
        hub_id = str(_request("POST", "/api/app/swimmer-add", body).get("id") or "")
        if not HUB_ID.match(hub_id):
            raise HubError("The club hub did not say which ID it gave them.", 502)
        wanted = {"name": name, "dob": born, "gender": gender, "squad": squad, "active": True}
        how = "added"
    swimmer = models.Swimmer(
        name=wanted.get("name") or name, dob=wanted.get("dob"), gender=wanted.get("gender"),
        squad=wanted.get("squad"), active=wanted.get("active", True), status=wanted.get("status", "active"),
        swimrankings_id=hub_id if hub_id.isdigit() else None, target_events=[],
    )
    db.add(swimmer)
    db.flush()
    db.add(models.ClubHubLink(swimmer_id=swimmer.id, hub_id=hub_id, hub_name=swimmer.name))
    db.commit()
    if found:
        take_club_organiser_numbers(db, {hub_id: found})
    db.refresh(swimmer)
    return swimmer, how


# ---------------------------------------------------------------------------
# Visitors: a swimmer from another squad at one of the coach's sessions
# ---------------------------------------------------------------------------

def visitor_choices(db: DBSession) -> list[dict]:
    """Everyone in the club, from the hub, who could visit: active, and not already in the squad here."""
    hub = read_swimmers()
    follow_id_changes(db, hub["id_changes"])
    here = {l.hub_id: l.swimmer for l in db.query(models.ClubHubLink).all()}
    out = []
    for h in hub["swimmers"]:
        if (h.get("status") or "active") != "active":
            continue
        swimmer = here.get(str(h["id"]))
        if swimmer and swimmer.status != "visitor":
            continue                                        # in the squad here: already on the register
        out.append({"hub_id": str(h["id"]), "name": h.get("name"), "squad": h.get("squad") or "",
                    "swimmer_id": swimmer.id if swimmer else None})
    return sorted(out, key=lambda v: (v["squad"].lower(), norm(v["name"])))


def add_visitor(db: DBSession, hub_id: str) -> models.Swimmer:
    """The swimmer here for a visitor from the hub: kept as a visitor, on a register only when added to it."""
    hub_id = str(hub_id or "").strip()
    link = db.query(models.ClubHubLink).filter(models.ClubHubLink.hub_id == hub_id).first()
    if link and link.swimmer:
        return link.swimmer
    hub = read_swimmers()
    found = next((h for h in hub["swimmers"] if str(h["id"]) == hub_id), None)
    if not found:
        raise HubError("That swimmer is not in the club hub's list.", 400)
    wanted = wanted_from_hub(found, None)
    swimmer = models.Swimmer(
        name=wanted.get("name") or hub_id, dob=wanted.get("dob"), gender=wanted.get("gender"), squad=wanted.get("squad"),
        active=True, status="visitor", swimrankings_id=hub_id if hub_id.isdigit() else None, target_events=[],
    )
    db.add(swimmer)
    db.flush()
    db.add(models.ClubHubLink(swimmer_id=swimmer.id, hub_id=hub_id, hub_name=swimmer.name))
    db.commit()
    take_club_organiser_numbers(db, {hub_id: found})
    db.refresh(swimmer)
    return swimmer


# ---------------------------------------------------------------------------
# Asking the hub: a squad move, or that a swimmer has left the club
# ---------------------------------------------------------------------------

REQUEST_KINDS = ("move", "leave")


def _store_request(db: DBSession, r: dict, swimmer_id: Optional[int] = None) -> models.ClubHubRequest:
    row = db.query(models.ClubHubRequest).filter(models.ClubHubRequest.hub_request_id == int(r["id"])).first()
    if row is None:
        if swimmer_id is None:
            link = db.query(models.ClubHubLink).filter(models.ClubHubLink.hub_id == str(r.get("swimmer"))).first()
            swimmer_id = link.swimmer_id if link else None
        row = models.ClubHubRequest(hub_request_id=int(r["id"]), swimmer_id=swimmer_id)
        db.add(row)
    row.kind, row.target, row.effective = r.get("kind") or "move", r.get("target") or "", r.get("effective") or ""
    row.note, row.status, row.asked_at = r.get("note") or None, r.get("status") or "pending", r.get("asked_at")
    row.decided_by, row.answer = r.get("decided_by") or None, r.get("answer") or None
    return row


def read_requests(db: DBSession) -> dict:
    """The asks this app made and what leadership decided, and the club's squads."""
    data = _request("GET", "/api/app/requests")
    for r in data.get("requests") or []:
        if isinstance(r, dict) and str(r.get("id") or "").isdigit() and (
                "(Coaching Assistant)" in str(r.get("asked_by") or "") or r.get("asked_by") == "Coaching Assistant"):
            _store_request(db, r)
    db.commit()
    squads = [s for s in data.get("squads") or [] if isinstance(s, str)]
    _last["squads"] = squads
    return {"squads": squads}


def ask(db: DBSession, swimmer: models.Swimmer, kind: str, squad: Optional[str], effective: Optional[str],
        note: Optional[str], reason: Optional[str] = None) -> models.ClubHubRequest:
    """Ask the hub's leadership to move a paired swimmer to another squad, or record that they have left."""
    link = link_for(db, swimmer.id)
    if not link:
        raise HubError("This swimmer is not paired with the club hub.", 400)
    if kind not in REQUEST_KINDS:
        raise HubError("Ask to move them to another squad, or say they have left the club.", 400)
    body = {"id": link.hub_id, "kind": kind}
    if kind == "move":
        body["squad"] = squad
    if effective:
        body["effective"] = effective
    if note:
        body["note"] = note
    if reason:
        body["reason"] = reason
    result = _request("POST", "/api/app/swimmer-request", body)
    row = _store_request(db, result.get("request") or {}, swimmer.id)
    db.commit()
    return row


def withdraw(db: DBSession, request_id: int) -> None:
    row = db.get(models.ClubHubRequest, request_id)
    if not row or row.status != "pending":
        raise HubError("That ask has already been decided.", 409)
    _request("POST", "/api/app/swimmer-request-withdraw", {"request": row.hub_request_id})
    row.status = "withdrawn"
    db.commit()


def request_out(row: models.ClubHubRequest) -> dict:
    return {"id": row.id, "swimmer_id": row.swimmer_id, "swimmer_name": row.swimmer.name if row.swimmer else None,
            "kind": row.kind, "target": row.target, "effective": row.effective, "note": row.note, "status": row.status,
            "decided_by": row.decided_by, "answer": row.answer, "asked_at": row.asked_at}


def pending_for(db: DBSession, swimmer_id: int) -> Optional[dict]:
    row = (db.query(models.ClubHubRequest)
           .filter(models.ClubHubRequest.swimmer_id == swimmer_id, models.ClubHubRequest.status == "pending")
           .order_by(models.ClubHubRequest.id.desc()).first())
    return request_out(row) if row else None


def hub_squads(db: DBSession) -> list[str]:
    """The club's squads, to ask for a move to (read from the hub, kept from the last read)."""
    if not _last.get("squads"):
        read_requests(db)
    return list(_last.get("squads") or [])


# ---------------------------------------------------------------------------
# Notices for the home page
# ---------------------------------------------------------------------------

NOTICE_DAYS = 60


def notices(db: DBSession) -> list[dict]:
    """What the coach should know from the hub, until dealt with or dismissed:

    - a new swimmer to put in a group (only when their squad's season plan has groups; gone once they are in one)
    - a swimmer who has left the club, or moved to a squad this app is not for
    - what leadership decided on an ask
    """
    from datetime import timedelta
    from backend.services import season_planner

    since = datetime.now(timezone.utc) - timedelta(days=NOTICE_DAYS)
    squads = coach_squads(db)
    out: list[dict] = []
    rows = (db.query(models.ClubHubChange)
            .filter(models.ClubHubChange.dismissed_at.is_(None), models.ClubHubChange.changed_at >= since,
                    models.ClubHubChange.field.in_(("added", "active", "squad")))
            .order_by(models.ClubHubChange.id.desc()).all())
    seen: set = set()
    for c in rows:
        swimmer = c.swimmer
        if not swimmer or (c.field, c.swimmer_id) in seen:
            continue
        seen.add((c.field, c.swimmer_id))
        if c.field == "added":
            try:
                week = season_planner.swimmer_week(db, swimmer)
            except Exception:  # noqa: BLE001 - a plan that will not open is no reason to hide the rest
                week = None
            if swimmer.active and swimmer.status == "active" and week and week.get("groups") and not week.get("on_plan"):
                out.append({"kind": "change", "id": c.id, "type": "new_swimmer", "swimmer_id": swimmer.id,
                            "swimmer_name": swimmer.name, "squad": swimmer.squad, "dismissable": True})
        elif c.field == "active" and c.new_value == "False":
            out.append({"kind": "change", "id": c.id, "type": "left", "swimmer_id": swimmer.id,
                        "swimmer_name": swimmer.name, "dismissable": True})
        elif c.field == "squad" and c.old_value in squads and c.new_value not in squads:
            out.append({"kind": "change", "id": c.id, "type": "moved", "swimmer_id": swimmer.id,
                        "swimmer_name": swimmer.name, "squad": c.new_value, "from": c.old_value, "dismissable": True})
    for r in (db.query(models.ClubHubRequest)
              .filter(models.ClubHubRequest.dismissed_at.is_(None), models.ClubHubRequest.status.in_(("approved", "declined")))
              .order_by(models.ClubHubRequest.id.desc()).limit(20)):
        out.append({**request_out(r), "ask": r.kind, "kind": "request", "type": r.status, "dismissable": True})
    return out


def dismiss(db: DBSession, kind: str, ident: int) -> bool:
    model = {"change": models.ClubHubChange, "request": models.ClubHubRequest}.get(kind)
    row = db.get(model, ident) if model else None
    if not row:
        return False
    row.dismissed_at = datetime.now(timezone.utc)
    db.commit()
    return True
