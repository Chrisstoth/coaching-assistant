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
Status here keeps what the hub does not know: a long-term injury, or a uni /
visiting swimmer. Paused in the hub is On Sabbatical here; Left takes them off
the squad. Each change is recorded so the coach can see why something moved.
"""

from __future__ import annotations

import os
import re
import threading
import time
from datetime import date, datetime, timezone
from urllib.parse import quote
from typing import Optional

import httpx
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services.club_organiser_links import _close, norm

HUB_URL = os.getenv("CLUB_HUB_URL", "https://bast.lanewatch.app").rstrip("/")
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
    """Every swimmer the hub knows and the IDs it has changed ({old: new})."""
    data = _request("GET", "/api/app/swimmers")
    swimmers = [s for s in data.get("swimmers") or [] if isinstance(s, dict) and HUB_ID.match(str(s.get("id") or ""))]
    changes = data.get("id_changes") or {}
    return {"swimmers": swimmers, "id_changes": changes if isinstance(changes, dict) else {}}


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
        for s in here if s.id not in linked_swimmers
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
    elif hub_status == "active" and current_status == "sabbatical":
        wanted["status"] = "active"        # back from a pause; an injury or uni / visiting is kept
    return wanted


def _text(value) -> Optional[str]:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, date) else str(value)


def bring_in(db: DBSession, hub: dict) -> dict:
    """Copy the hub's details over each paired swimmer and record what changed."""
    follow_id_changes(db, hub["id_changes"])
    by_id = {str(h["id"]): h for h in hub["swimmers"]}
    changed: list[dict] = []
    for link in db.query(models.ClubHubLink).all():
        h, swimmer = by_id.get(link.hub_id), link.swimmer
        if not h or not swimmer:
            continue
        wanted = wanted_from_hub(h, swimmer.status)
        if wanted.get("name") and link.hub_name != wanted["name"]:
            link.hub_name = wanted["name"]
        for field, value in wanted.items():
            old = getattr(swimmer, field)
            if old == value:
                continue
            setattr(swimmer, field, value)
            db.add(models.ClubHubChange(swimmer_id=swimmer.id, field=field, old_value=_text(old), new_value=_text(value)))
            changed.append({"swimmer_id": swimmer.id, "swimmer_name": swimmer.name, "field": field,
                            "old": _text(old), "new": _text(value)})
    db.commit()
    _prune(db)
    _last.update(read_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), error=None, read_clock=time.monotonic())
    return {"changed": changed, "read_at": _last["read_at"]}


def _prune(db: DBSession) -> None:
    keep = [r.id for r in db.query(models.ClubHubChange.id).order_by(models.ClubHubChange.id.desc()).limit(KEEP_CHANGES)]
    if len(keep) == KEEP_CHANGES:
        db.query(models.ClubHubChange).filter(models.ClubHubChange.id < min(keep)).delete(synchronize_session=False)
        db.commit()


def refresh(db: DBSession) -> dict:
    """Read the hub and bring its details in. Raises HubError if the hub cannot be read."""
    try:
        hub = read_swimmers()
    except HubError as exc:
        _last["error"] = str(exc)
        raise
    return bring_in(db, hub)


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
    return {"read_at": _last["read_at"], "error": _last["error"]}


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
