"""Sending a saved register to Club Organiser.

When the coach saves a register here, the same attendance goes to Club Organiser: a
background job reads that session's sheet there, ticks or unticks only the boxes that
differ from the register, then reads the sheet back to confirm. Club Organiser's tick is
a toggle, so nothing is ever sent blind.

The register is always saved first and never waits on this. What happened is kept in
club_organiser_sends so the screen can say so, and anything not sent is listed.

Skipped, with a reason, rather than guessed at:
  - no login stored, or the stored one was refused (never retried: it could lock the account)
  - a session that has not happened yet (Club Organiser shows no tick boxes for it)
  - a session whose timetable slot is not paired with a Club Organiser slot
  - swimmers with no Club Organiser number (listed, so the coach can pair them)
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Callable, Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import club_organiser as co
from backend.services import club_organiser_connection as connection
from backend.services.club_organiser import StepFailed
from backend.services.club_organiser_ticks import Site

OPERATION_TYPE = "club_organiser_send"
UNSENT_NOTE = {
    "future": "That session has not happened yet, and Club Organiser only takes ticks for sessions that have.",
    "no_slot": "This session is not one of the timetable sessions paired with a Club Organiser session.",
    "no_session": "Club Organiser has no session on that day for this slot.",
    "none": "Nobody on this register is paired with Club Organiser yet.",
}


class SendRetry(Exception):
    """Something passing went wrong (a timeout, a busy site): the queue may try again."""


def _today() -> date:
    return co._today()


def _record(db: DBSession, session_id: int) -> models.ClubOrganiserSend:
    row = db.query(models.ClubOrganiserSend).filter(models.ClubOrganiserSend.session_id == session_id).first()
    if not row:
        row = models.ClubOrganiserSend(session_id=session_id, status="queued")
        db.add(row)
        db.flush()
    return row


def send_out(row: Optional[models.ClubOrganiserSend]) -> Optional[dict]:
    if not row:
        return None
    return {"session_id": row.session_id, "status": row.status, "message": row.message,
            "detail": row.detail or {}, "attempted_at": row.attempted_at, "updated_at": row.updated_at}


def queue_for_register(db: DBSession, session: models.Session, revision: str, *, enqueue) -> Optional[dict]:
    """Called when a register is saved. Never raises into the save; returns the record to show.

    `enqueue` is the queue's enqueue function (kept as an argument so this stays testable)."""
    conn = connection.get(db)
    if not conn:
        return None                       # not connected: the register is simply not sent anywhere
    record = _record(db, session.id)
    record.revision = revision
    if conn.status == "refused":
        record.status, record.message = "needs_login", "Club Organiser refused the saved sign-in. Reconnect in Settings."
        db.commit()
        return send_out(record)
    if session.date > _today():
        record.status, record.message = "skipped", UNSENT_NOTE["future"]
        db.commit()
        return send_out(record)
    record.status, record.message, record.detail = "queued", "Waiting to send to Club Organiser.", None
    enqueue(
        db, operation_type=OPERATION_TYPE, title=f"Send register to Club Organiser · {session.title or session.date}",
        entity_type="session", entity_id=session.id, payload={"register_revision": revision},
        idempotency_key=f"club-organiser-send:{session.id}:{revision}",
    )
    db.commit()
    return send_out(record)


def requeue(db: DBSession, session_id: int, *, enqueue) -> Optional[dict]:
    """The coach asked to send again."""
    session = db.query(models.Session).filter(models.Session.id == session_id).first()
    if not session:
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return queue_for_register(db, session, f"{session.register_revision or 'x'}-{stamp}", enqueue=enqueue)


def _desired(db: DBSession, session: models.Session) -> tuple[dict, list]:
    """{Club Organiser number: should be ticked} for the paired swimmers, and swimmer ids not paired."""
    links = {l.swimmer_id: l.co_user_id for l in db.query(models.ClubOrganiserLink).all()}
    wanted, unpaired = {}, []
    for entry in db.query(models.SessionEntry).filter(models.SessionEntry.session_id == session.id).all():
        if entry.attended is None:
            continue
        number = links.get(entry.swimmer_id)
        if number:
            wanted[number] = bool(entry.attended)
        elif entry.attended:
            unpaired.append(entry.swimmer_id)   # absentees with no number need no tick either way
    return wanted, unpaired


def run_send(db: DBSession, session_id: int, *, last_attempt: bool = False,
             site_factory: Callable = Site, today: Optional[date] = None) -> str:
    """Do the send. Returns a one-line summary; raises SendRetry for trouble that may pass."""
    session = db.query(models.Session).filter(models.Session.id == session_id).first()
    if not session:
        raise ValueError("The related session no longer exists")
    record = _record(db, session_id)
    today = today or _today()

    def finish(status: str, message: str, detail: Optional[dict] = None) -> str:
        record.status, record.message, record.detail = status, message, detail
        record.attempted_at = datetime.now(timezone.utc)
        db.commit()
        return message

    creds = connection.credentials(db)
    if not creds:
        return finish("skipped", "No Club Organiser login is stored.")
    if creds["status"] == "refused":
        return finish("needs_login", "Club Organiser refused the saved sign-in. Reconnect in Settings.")
    if session.date > today:
        return finish("skipped", UNSENT_NOTE["future"])

    slot = (db.query(models.ClubOrganiserSlot).filter(models.ClubOrganiserSlot.pool_slot_id == session.pool_slot_id).first()
            if session.pool_slot_id else None)
    if not slot:
        return finish("skipped", UNSENT_NOTE["no_slot"])
    wanted, unpaired = _desired(db, session)
    if not wanted:
        return finish("skipped", UNSENT_NOTE["none"], {"unpaired": unpaired})

    record.status, record.message = "sending", "Sending to Club Organiser."
    db.commit()
    site = site_factory(creds["username"], creds["password"], creds["club_no"], creds["section_no"])
    try:
        try:
            site.sign_in()
        except StepFailed as exc:
            if exc.kind in ("credentials", "verification"):
                connection.mark_refused(db)     # never try the password again until reconnected
                return finish("needs_login", exc.diagnosis + " Reconnect in Settings.")
            raise SendRetry(exc.diagnosis)
        try:
            session_no = f"{slot.co_slot_id},{session.date.isoformat()}"
            if session_no not in {s["session_no"] for s in site.sessions()}:
                return finish("skipped", UNSENT_NOTE["no_session"], {"unpaired": unpaired})
            sheet = site.open_sheet(session_no)
            counts = {"ticked": 0, "unticked": 0, "already_right": 0}
            failed: list[dict] = []
            by_number = {l.co_user_id: l.swimmer_id for l in db.query(models.ClubOrganiserLink).all()}
            for number, want in wanted.items():
                box = sheet["boxes"].get(number)
                if not box:
                    failed.append({"swimmer_id": by_number.get(number), "reason": "not on the Club Organiser sheet"})
                    continue
                if box["ticked"] == want:
                    counts["already_right"] += 1
                    continue
                try:
                    now = site.tick(sheet, number)
                    if now != want:                      # the page was stale: it flipped the wrong way, flip it back once
                        now = site.tick(sheet, number)
                except StepFailed:
                    failed.append({"swimmer_id": by_number.get(number), "reason": "Club Organiser refused the tick"})
                    continue
                if now != want:
                    failed.append({"swimmer_id": by_number.get(number), "reason": "Club Organiser would not change it"})
                else:
                    counts["ticked" if want else "unticked"] += 1
            # confirm every box that should be right, by reading the sheet again
            again = site.open_sheet(session_no)["boxes"]
            bad = {f["swimmer_id"] for f in failed}
            for number, want in wanted.items():
                box = again.get(number)
                if box is not None and box["ticked"] != want and by_number.get(number) not in bad:
                    failed.append({"swimmer_id": by_number.get(number), "reason": "could not confirm it on the sheet"})
        except StepFailed as exc:
            if exc.kind == "blocked" or last_attempt:
                return finish("failed", exc.diagnosis)
            raise SendRetry(exc.diagnosis)
    finally:
        site.close()

    detail = {**counts, "failed": failed, "unpaired": unpaired, "session_no": session_no}
    changed = counts["ticked"] + counts["unticked"]
    parts = []
    if changed:
        parts.append(f"{counts['ticked']} ticked, {counts['unticked']} unticked")
    parts.append(f"{counts['already_right']} already right")
    if failed:
        parts.append(f"{len(failed)} could not be sent")
    if unpaired:
        parts.append(f"{len(unpaired)} not paired with Club Organiser")
    status = "partial" if failed else "sent"
    return finish(status, "Sent to Club Organiser: " + ", ".join(parts) + ".", detail)


def run_operation(row: models.AIOperation, db: DBSession, *, site_factory: Callable = Site) -> str:
    """The queue's entry point. A retryable problem raises so the queue tries again."""
    last = (row.attempts or 0) >= (row.max_attempts or 3)
    try:
        return run_send(db, row.entity_id, last_attempt=last, site_factory=site_factory)
    except SendRetry as exc:
        if last:
            record = _record(db, row.entity_id)
            record.status, record.message = "failed", f"Could not send to Club Organiser: {exc}"
            record.attempted_at = datetime.now(timezone.utc)
            db.commit()
            return record.message
        raise
