"""The club's competition calendar, from the club hub.

When this app is linked to a club hub, leadership keeps the competition calendar there (the Coaching organiser):
name, venue, dates and days, level and entry. Those come in here as meets, paired with a meet already here when
it's plainly the same one (same start date and name), so the coach's entries, targets and timetable stay on it.
The coach can hide a hub meet that isn't for their squads. Everything else about a meet (entries, targets, its
timetable, course, licence, notes) is still the coach's.

On its own, this app keeps its meets exactly as before. Linked, meets the coach adds here stay here (the hub's
calendar is leadership's), marked as not in the club hub.

Read when it matters: as the meets are listed (at most every couple of minutes) and in the daily backstop.
"""

from __future__ import annotations

import re
import threading
import time
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import club_hub

FRESH_SECONDS = 120
KEEP_PAST_DAYS = 7          # a hub meet that finished longer ago than this isn't added here (it's still paired if it is)
HUB_FIELDS = ("name", "date", "date_to", "location", "level", "entry_rule")
LEVELS = {"club", "county", "regional", "national", "international"}
ENTRIES = {"qualifying", "selected", "para"}          # open is no rule at all
_last: dict = {"clock": None, "error": None}
_reading = threading.Lock()


def _date(value) -> Optional[date]:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _words(name: str) -> set[str]:
    return {w for w in re.sub(r"[^a-z0-9 ]+", " ", (name or "").lower()).split() if len(w) > 2 and not w.isdigit()}


def same_meet(local: models.Meet, hub: dict) -> bool:
    """Plainly the same gala: same start date and the same or a very similar name."""
    start = _date(hub.get("date_from"))
    if not local.date or not start or abs((local.date - start).days) > 1:
        return False
    a, b = _words(local.name), _words(hub.get("name"))
    if not a or not b:
        return False
    return a == b or len(a & b) / min(len(a), len(b)) >= 0.6


def wanted(hub: dict) -> dict:
    level = str(hub.get("level") or "").lower()
    entry = str(hub.get("entry") or "").lower()
    return {
        "name": (hub.get("name") or "Competition").strip()[:200],
        "date": _date(hub.get("date_from")),
        "date_to": _date(hub.get("date_to")) or _date(hub.get("date_from")),
        "location": (hub.get("venue") or "").strip() or None,
        "level": level if level in LEVELS else None,
        "entry_rule": entry if entry in ENTRIES else None,
    }


def bring_in(db: DBSession, meets: list[dict], today: Optional[date] = None) -> dict:
    today = today or date.today()
    paired = {m.hub_meet_id: m for m in db.query(models.Meet).filter(models.Meet.hub_meet_id.isnot(None)).all()}
    unpaired = db.query(models.Meet).filter(models.Meet.hub_meet_id.is_(None)).all()
    added = updated = 0
    seen = set()
    for hub in meets:
        hub_id = str(hub.get("id") or "")
        if not hub_id or not _date(hub.get("date_from")):
            continue
        seen.add(hub_id)
        row = paired.get(hub_id)
        if not row:
            row = next((m for m in unpaired if same_meet(m, hub)), None)
            if row:
                unpaired.remove(row)
            elif (_date(hub.get("date_to")) or _date(hub.get("date_from"))) < today - timedelta(days=KEEP_PAST_DAYS):
                continue
            else:
                row = models.Meet(hub_hidden=False)
                db.add(row)
                added += 1
            row.hub_meet_id = hub_id
        changed = False
        for field, value in wanted(hub).items():
            if getattr(row, field) != value:
                setattr(row, field, value)
                changed = True
        days = [d["date"] for d in hub.get("days") or [] if isinstance(d, dict) and _date(d.get("date"))]
        if (row.hub_days or []) != days:
            row.hub_days = days
            changed = True
        if changed and row.id:
            updated += 1
    removed = 0
    for hub_id, row in paired.items():
        if hub_id not in seen and (row.date_to or row.date or today) >= today - timedelta(days=60):
            row.hub_meet_id = None          # gone from the hub's calendar: it stays here, as the coach's own
            removed += 1
    db.commit()
    return {"added": added, "updated": updated, "removed": removed}


def refresh(db: DBSession) -> dict:
    """Read the hub's calendar now. Raises club_hub.HubError if the hub can't be read."""
    data = club_hub._request("GET", "/api/app/meets")
    result = bring_in(db, data.get("meets") or [])
    _last.update(clock=time.monotonic(), error=None)
    return result


def check(db: DBSession) -> dict:
    """Read the hub's calendar if it matters: linked, and not read in the last couple of minutes. Never raises."""
    if not club_hub.in_use(db):
        return {"checked": False}
    if _last["clock"] is not None and time.monotonic() - _last["clock"] < FRESH_SECONDS:
        return {"checked": False}
    if not _reading.acquire(blocking=False):
        return {"checked": False}
    try:
        _last["clock"] = time.monotonic()
        return {"checked": True, **refresh(db)}
    except club_hub.HubError as exc:
        _last["error"] = str(exc)
        return {"checked": False, "error": str(exc)}
    finally:
        _reading.release()


def locked_fields(meet: models.Meet) -> set[str]:
    """What the hub owns on this meet, so the coach changes it there."""
    return set(HUB_FIELDS) if club_hub.hub_copy(meet, "hub_meet_id") else set()
