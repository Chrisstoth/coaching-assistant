"""Race results from the club hub.

When this app is linked to a club hub, the hub owns the club's results (it imports gala results and the Swimming
Results history). The results of this coach's paired swimmers come in here as swims, so personal bests, qualifying
times, entries and the staff all use the same results as the hub. A private swimmer is not in the hub, so their
results stay the coach's to import, as before.

The hub only ever adds results (or gives one its splits), so each result's row number there says what is new:
a swim here keeps the hub's row number (hub_result_id), the newest one is where the next read starts, and a swimmer
paired since the last read gets their whole history once. A swim already here, however it arrived (a results file,
typed in from a gala), is not added twice: it is given the hub's row number, and the splits or points it lacks.
The daily read takes every result again, so splits the hub adds to an older result come in too.

Read when it matters: as a swimmer's page, the swimmer list, the register or the meets open (at most every couple of
minutes, in the background so the page doesn't wait), and once a day.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from datetime import date
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import club_hub
from backend.services.importer import _swim_key

FRESH_SECONDS = 120
MAX_PAGES = 40
SOURCE = "club_hub"
COURSES = {"SC": "SCM", "LC": "LCM", "SCM": "SCM", "LCM": "LCM"}
ROUNDS = {"H": "Heat", "F": "Final", "S": "Semi"}         # other codes (C, R, Lead-off) are kept as the hub writes them
_last: dict = {"clock": None, "error": None, "result": None}
_reading = threading.Lock()
log = logging.getLogger(__name__)


def _date(value) -> Optional[date]:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def swim_from(row: dict) -> Optional[dict]:
    """The hub's result as this app keeps a swim, or None when it can't be one (no event, time, date or course)."""
    base = " ".join(str(row.get("event") or "").split())
    course = COURSES.get(str(row.get("course") or "").upper())
    swum = _date(row.get("swum"))
    try:
        seconds = float(row.get("seconds"))
    except (TypeError, ValueError):
        return None
    if not base or not course or not swum or seconds <= 0:
        return None
    found = re.match(r"^(\d+)\s+(.+)$", base)
    raw_round = str(row.get("round") or "").strip()
    splits = [value for value in (row.get("splits") or [])]
    return {
        "event": f"{base} {course}",
        "stroke": found.group(2).strip() if found else base,
        "distance": int(found.group(1)) if found else None,
        "course": course,
        "time_seconds": round(seconds, 2),
        "wa_points": float(row["points"]) if row.get("points") not in (None, "") else None,
        "date": swum,
        "meet": " ".join(str(row.get("meet") or "").split()) or None,
        # League galas: in the results, but not a licensed meet, so they never count for qualifying times.
        "level": "Unlicensed" if row.get("unlicensed") else None,
        "round": ROUNDS.get(raw_round.upper(), raw_round) or None,
        "splits": splits if any(value is not None for value in splits) else None,
    }


def bring_in(db: DBSession, rows: list[dict], links: dict[str, int]) -> dict:
    """Add the hub's results that aren't here; give swims already here the hub's row number and missing splits."""
    swimmer_ids = {links[str(row.get("swimmer"))] for row in rows if str(row.get("swimmer")) in links}
    known: dict[tuple, models.SwimTime] = {}
    if swimmer_ids:
        for swim in db.query(models.SwimTime).filter(models.SwimTime.swimmer_id.in_(swimmer_ids)).all():
            known.setdefault(_swim_key(swim.swimmer_id, swim.event, swim.course, swim.date, swim.time_seconds), swim)
    added = matched = splits_added = skipped = 0
    touched: set[int] = set()
    for row in rows:
        swimmer_id = links.get(str(row.get("swimmer")))
        swim = swim_from(row)
        if not swimmer_id or not swim:
            skipped += 1
            continue
        key = _swim_key(swimmer_id, swim["event"], swim["course"], swim["date"], swim["time_seconds"])
        existing = known.get(key) or known.get(key[:2] + (None,) + key[3:])
        if existing:
            if existing.hub_result_id is None:
                existing.hub_result_id = int(row["n"])
                matched += 1
            if swim["splits"] and not existing.splits:
                existing.splits = swim["splits"]
                splits_added += 1
                touched.add(swimmer_id)
            if existing.wa_points is None and swim["wa_points"] is not None:
                existing.wa_points = swim["wa_points"]
            continue
        new = models.SwimTime(swimmer_id=swimmer_id, source=SOURCE, hub_result_id=int(row["n"]), **swim)
        db.add(new)
        known[key] = new
        added += 1
        touched.add(swimmer_id)
    db.commit()
    return {"added": added, "matched": matched, "splits_added": splits_added, "skipped": skipped, "touched": touched}


def _after_new_swims(db: DBSession, swimmer_ids: set[int]) -> dict:
    """What an import does next: relays out of the individual swims, qualifying times compared again, swims tied to
    the galas they were swum at, and (in the background) paired with races analysed in LaneWatch."""
    from backend.routers.times import _refresh_confirmed_qualification_sets
    from backend.services.lanewatch import pair_races_quietly
    from backend.services.meet_links import link_swims_to_meets
    from backend.services.relays import move_relays_out
    out = {"relay_swims_moved": move_relays_out(db),
           "qualification_sets_refreshed": _refresh_confirmed_qualification_sets(db),
           "swims_linked_to_galas": link_swims_to_meets(db, swimmer_ids)}
    threading.Thread(target=pair_races_quietly, args=(sorted(swimmer_ids),), daemon=True).start()
    return out


def _read(swimmers: list[str], after: int) -> list[dict]:
    rows: list[dict] = []
    for _ in range(MAX_PAGES):
        page = club_hub._request("POST", "/api/app/results", {"swimmers": swimmers, "after": after})
        rows.extend(page.get("results") or [])
        after = int(page.get("last") or after)
        if not page.get("more"):
            break
    return rows


def refresh(db: DBSession, full: bool = True) -> dict:
    """Read the hub's results for the paired swimmers. full: every result (the daily read); otherwise only what was
    added since the last read, plus the whole history of anyone paired since. Raises club_hub.HubError."""
    links = {link.hub_id: link.swimmer_id for link in db.query(models.ClubHubLink).all()}
    if not links:
        return {"added": 0}
    if full:
        rows = _read(sorted(links), 0)
    else:
        seen = {sid for (sid,) in db.query(models.SwimTime.swimmer_id).filter(models.SwimTime.hub_result_id.isnot(None)).distinct()}
        cursor = db.query(func.max(models.SwimTime.hub_result_id)).scalar() or 0
        new = sorted(hub_id for hub_id, sid in links.items() if sid not in seen)
        old = sorted(hub_id for hub_id, sid in links.items() if sid in seen)
        rows = (_read(new, 0) if new else []) + (_read(old, cursor) if old else [])
    result = bring_in(db, rows, links)
    touched = result.pop("touched")
    if touched:
        result.update(_after_new_swims(db, touched))
    _last.update(clock=time.monotonic(), error=None, result=result)
    return result


def _read_in_background() -> None:
    from backend.database import SessionLocal
    try:
        with SessionLocal() as db:
            refresh(db, full=False)
    except club_hub.HubError as exc:
        _last["error"] = str(exc)
    except Exception:  # noqa: BLE001 - a background read never breaks a page
        log.exception("Reading results from the club hub failed")
    finally:
        _reading.release()


def check(db: DBSession) -> dict:
    """Read new results if it matters: linked, and not read in the last couple of minutes. In the background, so the
    page doesn't wait; the swims show the next time it loads. Never raises."""
    if not club_hub.in_use(db):
        return {"checked": False}
    if _last["clock"] is not None and time.monotonic() - _last["clock"] < FRESH_SECONDS:
        return {"checked": False}
    if not _reading.acquire(blocking=False):
        return {"checked": False}
    _last["clock"] = time.monotonic()
    threading.Thread(target=_read_in_background, daemon=True).start()
    return {"checked": True}
