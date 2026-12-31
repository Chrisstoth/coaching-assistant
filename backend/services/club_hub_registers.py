"""One register per session, the same here and in the club hub.

When the club hub is in use (connected, and this app's swimmers paired with it), registers go through it:

    saved here   -> queue_for_register -> the queue POSTs it to the hub -> the hub sends it to Club Organiser
    saved in the hub, or found on Club Organiser later (that evening, a week on, four weeks on)
                 -> pull reads the hub's changes every few minutes -> In / Out here, and workloads, follow

The hub is the only app that sends to Club Organiser, so this app no longer ticks boxes there itself (it still does
when no hub is in use: club_organiser_send). How the hub's send went comes back with each change and is shown on the
register as before (club_organiser_sends).

Only In and Out travel. Groups, how a swimmer went and observations stay here. A register is matched by date, squad
and start time (within NEAR_MINUTES), as the hub does; swimmers by their hub pairing (club_hub_links).

Workloads: a session already finished here gets its swimmer loads redone for anyone whose mark changed. Someone now
In is given the group they were down for (the group done, else the group planned, else the group they were picked
for, else the session's only group); with no group to go by, no load is guessed.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import club_hub
from backend.services import club_organiser_send as co_send
from backend.services.club_hub import HubError
from backend.services.session_builder import swum_volume

OPERATION_TYPE = "club_hub_register"
NEAR_MINUTES = 20
PULL_SECONDS = 180
FIRST_DAYS = 28           # the first read only applies registers this recent: older ones were settled long ago
MAX_PAGES = 10
STATUSES = {"queued", "sending", "sent", "partial", "failed", "needs_login", "skipped"}
FROM = {"hub": "the club hub", "coaching-assistant": "this app",
        "club-organiser": "Club Organiser", "club-organiser-correction": "a correction on Club Organiser"}
log = logging.getLogger(__name__)


def _today() -> date:
    return co_send._today()


def _minutes(hhmm) -> Optional[int]:
    found = re.fullmatch(r"(\d{1,2}):(\d{2})", str(hhmm or "").strip())
    return int(found[1]) * 60 + int(found[2]) if found else None


def _squad(text) -> str:
    return " ".join(str(text or "").lower().split())


def same_squad(ours, theirs: list) -> bool:
    """Bronze here covers Bronze 1 and Bronze 2 in the hub, and the other way round."""
    mine = _squad(ours)
    if not mine:
        return False
    for other in theirs or []:
        other = _squad(other)
        if other and (other == mine or other.startswith(mine + " ") or mine.startswith(other + " ")):
            return True
    return False


def _links(db: DBSession) -> dict:
    return {l.swimmer_id: l.hub_id for l in db.query(models.ClubHubLink).all()}


def _private_session(db: DBSession, session: models.Session) -> bool:
    """Everyone on the register is a private swimmer: the club's hub has no part in it."""
    flags = [bool(private) for (private,) in db.query(models.Swimmer.private_swimmer)
             .join(models.SessionEntry, models.SessionEntry.swimmer_id == models.Swimmer.id)
             .filter(models.SessionEntry.session_id == session.id).all()]
    return bool(flags) and all(flags)


def _pending(db: DBSession, session_id: int) -> bool:
    return db.query(models.AIOperation.id).filter(
        models.AIOperation.operation_type == OPERATION_TYPE, models.AIOperation.entity_id == session_id,
        models.AIOperation.status.in_(("queued", "running")),
    ).first() is not None


# ---------------------------------------------------------------------------
# Saved here: to the hub
# ---------------------------------------------------------------------------

def queue_for_register(db: DBSession, session: models.Session, revision: str, *, enqueue) -> Optional[dict]:
    """Called when a register is saved. None when the hub is not in use (the caller sends to Club Organiser itself),
    or when it is a private session: everyone on it is a private swimmer, coached outside the club."""
    if not club_hub.in_use(db) or _private_session(db, session):
        return None
    record = co_send._record(db, session.id)
    record.revision = revision
    record.status, record.message, record.detail = "queued", "Waiting to send to the club hub.", None
    enqueue(
        db, operation_type=OPERATION_TYPE, title=f"Send register to the club hub · {session.title or session.date}",
        entity_type="session", entity_id=session.id, payload={"register_revision": revision},
        idempotency_key=f"club-hub-register:{session.id}:{revision}",
    )
    db.commit()
    return co_send.send_out(record)


def body_for(db: DBSession, session: models.Session) -> tuple[dict, list]:
    """What the hub is sent, and the swimmers here marked In with no hub pairing (they cannot go)."""
    links = _links(db)
    present, absent, unpaired = [], [], []
    for entry in db.query(models.SessionEntry).filter(models.SessionEntry.session_id == session.id).all():
        if entry.attended is None:
            continue
        hub_id = links.get(entry.swimmer_id)
        if hub_id:
            (present if entry.attended else absent).append(hub_id)
        elif entry.attended:
            unpaired.append(entry.swimmer_id)
    saved = session.register_client_saved_at or session.register_saved_at
    if saved and saved.tzinfo is None:
        saved = saved.replace(tzinfo=timezone.utc)
    return {
        "date": session.date.isoformat(), "squad": session.squad or "", "start": session.start_time or "",
        "present": present, "absent": absent,
        # the hub compares this with its own changes, which are in club time
        "saved_at": saved.astimezone(_club_zone()).replace(tzinfo=None).isoformat(timespec="seconds") if saved else "",
    }, unpaired


def _club_zone():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Europe/London")
    except Exception:  # noqa: BLE001 - no tz database: UTC is at most an hour out
        return timezone.utc


def show_status(record: models.ClubOrganiserSend, reg: dict, unpaired: Optional[list] = None) -> None:
    """Put how the hub's Club Organiser send went on the register here."""
    co = reg.get("club_organiser") if isinstance(reg, dict) else None
    detail = dict(record.detail or {})
    detail["via_hub"] = True
    if unpaired is not None:
        detail["unpaired"] = unpaired
    if co and str(co.get("status")) in STATUSES:
        record.status = str(co["status"])
        record.message = str(co.get("message") or "")[:400] or "Sent to the club hub."
        detail["local"] = co.get("local") or []
    else:
        record.status, record.message = "sent", "Saved in the club hub. The hub does not send to Club Organiser for this session."
    if unpaired:
        record.message += f" {len(unpaired)} here {'is' if len(unpaired) == 1 else 'are'} not paired with the club hub."
    record.detail = detail
    record.attempted_at = datetime.now(timezone.utc)


def run_send(db: DBSession, session_id: int, *, last_attempt: bool = False, request: Callable = None) -> str:
    request = request or club_hub._request
    session = db.query(models.Session).filter(models.Session.id == session_id).first()
    if not session:
        raise ValueError("The related session no longer exists")
    record = co_send._record(db, session_id)
    body, unpaired = body_for(db, session)
    record.status, record.message = "sending", "Sending to the club hub."
    db.commit()
    try:
        answer = request("POST", "/api/app/register", body)
    except HubError as exc:
        if exc.status in (502, 503) and not last_attempt:
            record.status, record.message = "queued", f"Waiting to send to the club hub: {exc}"
            db.commit()
            raise co_send.SendRetry(str(exc))
        record.status, record.message = "failed", f"The club hub did not take this register: {exc}"
        record.detail = {"via_hub": True, "unpaired": unpaired}
        record.attempted_at = datetime.now(timezone.utc)
        db.commit()
        return record.message
    if answer.get("kept") == "hub":            # it was changed in the hub after this was saved: the hub's stays
        apply_register(db, session, answer)
    show_status(record, answer, unpaired)
    # Not remembered here: the pull's cursor must only move by reading, or changes between would be skipped.
    db.commit()
    return record.message


def run_operation(row: models.AIOperation, db: DBSession, *, request: Callable = None) -> str:
    last = (row.attempts or 0) >= (row.max_attempts or 3)
    try:
        return run_send(db, row.entity_id, last_attempt=last, request=request)
    except co_send.SendRetry as exc:
        if last:
            record = co_send._record(db, row.entity_id)
            record.status, record.message = "failed", f"Could not reach the club hub: {exc}"
            db.commit()
            return record.message
        raise


# ---------------------------------------------------------------------------
# Changed in the hub (or on Club Organiser): to here
# ---------------------------------------------------------------------------

def find_session(db: DBSession, reg: dict) -> Optional[models.Session]:
    """The session here for a hub register. A session moved in the hub is tried first at its usual day and time (where
    the club's weekly timetable, and Club Organiser, still have it), then where it is held now."""
    usual = (reg.get("usual_date"), reg.get("usual_start"))
    if usual[0] and usual[1] and usual != (reg.get("date"), reg.get("start")):
        found = _session_at(db, usual[0], usual[1], reg.get("squads") or [])
        if found:
            return found
    return _session_at(db, reg.get("date"), reg.get("start"), reg.get("squads") or [])


def _session_at(db: DBSession, on_date, start, squads) -> Optional[models.Session]:
    try:
        day = date.fromisoformat(str(on_date)[:10])
    except ValueError:
        return None
    reg = {"start": start, "squads": squads}
    wanted = _minutes(reg.get("start"))
    found = []
    for s in db.query(models.Session).filter(models.Session.date == day).all():
        if (s.status or "") == "cancelled" or not same_squad(s.squad, reg.get("squads") or []):
            continue
        mine = _minutes(s.start_time)
        gap = abs(mine - wanted) if mine is not None and wanted is not None else 0
        found.append((gap, s.id, s))
    found.sort(key=lambda f: (f[0], f[1]))
    if not found or found[0][0] > NEAR_MINUTES:
        return None
    if len(found) > 1 and found[1][0] == found[0][0]:
        return None                                    # two sessions just as close: never guess
    return found[0][2]


def _group_for(session: models.Session, entry: models.SessionEntry) -> Optional[int]:
    if entry.group_done:
        return entry.group_done
    if entry.group_planned:
        return entry.group_planned
    groups = list(session.groups or [])
    picked = [g.group_number for g in groups if entry.swimmer_id in (g.target_swimmer_ids or [])]
    if len(picked) == 1:
        return picked[0]
    if len(groups) == 1:
        return groups[0].group_number
    return None


def redo_load(db: DBSession, session: models.Session, entry: models.SessionEntry) -> str:
    """The swimmer's load for a finished session, after their mark changed. Returns what happened."""
    query = db.query(models.SwimmerSessionLoad).filter(
        models.SwimmerSessionLoad.swimmer_id == entry.swimmer_id, models.SwimmerSessionLoad.session_id == session.id)
    if not entry.attended:
        return "removed" if query.delete() else ""
    group = _group_for(session, entry)
    if not group:
        return "no_group"
    volume, sub_label = swum_volume(session.groups, entry.swimmer_id, group, entry.sub_group_done or entry.sub_group_planned)
    if not volume:
        return "no_group"
    load = query.first()
    if load:
        load.group_number, load.sub_group_label, load.volume_breakdown = group, sub_label, volume
    else:
        db.add(models.SwimmerSessionLoad(swimmer_id=entry.swimmer_id, session_id=session.id, session_date=session.date,
                                         group_number=group, sub_group_label=sub_label, volume_breakdown=volume))
    return "added"


def apply_register(db: DBSession, session: models.Session, reg: dict) -> dict:
    """Make In / Out here what the hub has. Swimmers the hub does not mention are left as they are."""
    by_hub = {hub_id: swimmer_id for swimmer_id, hub_id in _links(db).items()}
    wanted = {}
    for hub_id in reg.get("absent") or []:
        if str(hub_id) in by_hub:
            wanted[by_hub[str(hub_id)]] = False
    for hub_id in reg.get("present") or []:
        if str(hub_id) in by_hub:
            wanted[by_hub[str(hub_id)]] = True
    not_here = [h for h in reg.get("present") or [] if str(h) not in by_hub]
    entries = {e.swimmer_id: e for e in db.query(models.SessionEntry).filter(models.SessionEntry.session_id == session.id).all()}
    known = {sid for (sid,) in db.query(models.Swimmer.id).filter(models.Swimmer.id.in_(list(wanted) or [0])).all()}
    done = {"in": 0, "out": 0, "loads": 0, "no_group": 0, "not_here": len(not_here)}
    finished = (session.status or "") == "completed"
    for swimmer_id, here in wanted.items():
        if swimmer_id not in known:
            continue
        entry = entries.get(swimmer_id)
        if entry and entry.attended is here:
            continue
        if entry is None:
            if not here:
                continue                      # Out and never on the register here: nothing to record
            entry = models.SessionEntry(session_id=session.id, swimmer_id=swimmer_id)
            db.add(entry)
        entry.attended = here
        if not here:
            entry.response = None
        db.flush()
        done["in" if here else "out"] += 1
        if finished:
            what = redo_load(db, session, entry)
            if what in ("added", "removed"):
                done["loads"] += 1
            elif what == "no_group":
                done["no_group"] += 1
    if (done["in"] or done["out"]) and not session.register_saved_at:
        session.register_saved_at = datetime.now(timezone.utc)
    return done


def _remember(db: DBSession, reg: dict, session_id: Optional[int], note: str) -> None:
    try:
        day = date.fromisoformat(str(reg.get("date"))[:10])
    except ValueError:
        return
    ref = str(reg.get("session") or "")
    if not ref:
        return
    row = db.query(models.ClubHubRegister).filter(models.ClubHubRegister.hub_session == ref,
                                                  models.ClubHubRegister.date == day).first()
    if not row:
        row = models.ClubHubRegister(hub_session=ref, date=day, revision=0)
        db.add(row)
    row.revision = max(int(reg.get("revision") or 0), row.revision or 0)
    row.origin = str(reg.get("origin") or "")[:40]
    row.session_id = session_id
    row.note = note[:400]
    db.flush()


def cursor(db: DBSession) -> int:
    row = db.query(models.ClubHubRegister.revision).order_by(models.ClubHubRegister.revision.desc()).first()
    return int(row[0]) if row else 0


def take(db: DBSession, reg: dict, *, first: bool) -> str:
    """One register from the hub's changes. Returns what was done with it, for the log."""
    session = find_session(db, reg)
    if not session:
        _remember(db, reg, None, f"No session here for {', '.join(reg.get('squads') or []) or 'that squad'} at {reg.get('start') or '?'}.")
        return "no_session"
    record = db.query(models.ClubOrganiserSend).filter(models.ClubOrganiserSend.session_id == session.id).first()
    origin = str(reg.get("origin") or "hub")
    if first and session.date < _today() - timedelta(days=FIRST_DAYS):
        _remember(db, reg, session.id, "Older than the first read: left as it was.")
        return "old"
    if origin == "coaching-assistant" or _pending(db, session.id):
        # Our own register coming back (or one about to go): the marks here are the same or newer. Only the send status is news.
        if record and (record.detail or {}).get("via_hub"):
            show_status(record, reg)
        _remember(db, reg, session.id, "Sent from here.")
        return "status"
    done = apply_register(db, session, reg)
    record = record or (co_send._record(db, session.id) if reg.get("club_organiser") else None)
    if record:
        show_status(record, reg)
    parts = []
    if done["in"] or done["out"]:
        parts.append(f"{done['in']} now In, {done['out']} now Out")
    if done["loads"]:
        parts.append(f"{done['loads']} workload{'' if done['loads'] == 1 else 's'} redone")
    if done["no_group"]:
        parts.append(f"{done['no_group']} with no group, so no workload")
    if done["not_here"]:
        parts.append(f"{done['not_here']} In there who are not swimmers here")
    _remember(db, reg, session.id, f"From {FROM.get(origin, 'the club hub')}: " + ("; ".join(parts) if parts else "no change") + ".")
    return "applied" if done["in"] or done["out"] else "same"


def pull(db: DBSession, *, request: Callable = None) -> dict:
    """Read the hub's register changes since the last read, and apply them."""
    request = request or club_hub._request
    counts = {"read": 0, "applied": 0, "same": 0, "status": 0, "no_session": 0, "old": 0}
    since = cursor(db)
    first = since == 0
    for _ in range(MAX_PAGES):
        data = request("GET", f"/api/app/registers?since={since}")
        regs = [r for r in data.get("registers") or [] if isinstance(r, dict)]
        for reg in regs:
            try:
                what = take(db, reg, first=first)
            except Exception:  # noqa: BLE001 - one odd register must not stop the rest
                db.rollback()
                log.exception("Could not apply the hub's register %s %s", reg.get("session"), reg.get("date"))
                what = "no_session"
                _remember(db, reg, None, "Could not be applied here.")
            counts[what] += 1
            counts["read"] += 1
            db.commit()
        newest = max([int(r.get("revision") or 0) for r in regs] + [since])
        if not data.get("more") or newest <= since:
            break
        since = newest
    return counts


async def run_loop() -> None:
    """Every few minutes, while the hub is in use, bring its register changes in."""
    import asyncio
    from backend.database import SessionLocal

    def once() -> None:
        db = SessionLocal()
        try:
            if club_hub.in_use(db):
                pull(db)
        except HubError as exc:
            log.warning("Club hub registers read failed: %s", exc)
        except Exception:
            db.rollback()
            log.exception("Club hub registers read failed")
        finally:
            db.close()

    await asyncio.sleep(90)
    while True:
        await asyncio.to_thread(once)
        await asyncio.sleep(PULL_SECONDS)


def requeue(db: DBSession, session_id: int, *, enqueue) -> Optional[dict]:
    """The coach asked to send again. None when the hub is not in use."""
    session = db.query(models.Session).filter(models.Session.id == session_id).first()
    if not session or not club_hub.in_use(db):
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return queue_for_register(db, session, f"{session.register_revision or 'x'}-{stamp}", enqueue=enqueue)
