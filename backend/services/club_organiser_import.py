"""Reading a register that was already taken on Club Organiser.

For a session that has happened, this opens its sheet on Club Organiser and says who is
ticked there, as our swimmers. It changes nothing on either side: the register page fills
itself in from the answer, and the coach checks it and saves as usual.

Anything Club Organiser can't answer for is listed, never guessed: swimmers here with no
Club Organiser number or not on that sheet keep whatever the register already says.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import club_organiser as co
from backend.services import club_organiser_connection as connection
from backend.services.club_organiser import StepFailed
from backend.services.club_organiser_send import UNSENT_NOTE
from backend.services.club_organiser_ticks import Site

NEEDS_SIGN_IN = 428       # the register asks for the login there and then. Never 401: that signs the coach out of the app
SENDING_FOR = timedelta(minutes=5)      # a send still "going" after this has stalled


class ImportProblem(Exception):
    """Could not read it, in words for the coach. `status` is the HTTP code to answer with."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def _still_sending(db: DBSession, session_id: int) -> bool:
    """Our own save is on its way there, so the sheet may be half done."""
    row = db.query(models.ClubOrganiserSend).filter(models.ClubOrganiserSend.session_id == session_id).first()
    if not row or row.status not in ("queued", "sending") or not row.updated_at:
        return False
    at = row.updated_at if row.updated_at.tzinfo else row.updated_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - at < SENDING_FOR


def read_register(db: DBSession, session: models.Session, *, site_factory: Callable = Site,
                  today: Optional[date] = None) -> dict:
    creds = connection.credentials(db)
    if not creds:
        raise ImportProblem("You're not signed in to Club Organiser yet. Sign in and the import carries on.", NEEDS_SIGN_IN)
    if creds["status"] == "refused":
        raise ImportProblem("Club Organiser refused the saved login. Sign in again and the import carries on.", NEEDS_SIGN_IN)
    if session.date > (today or co._today()):
        raise ImportProblem("That session hasn't happened yet, so there is no register to import.")
    slot = (db.query(models.ClubOrganiserSlot).filter(
        models.ClubOrganiserSlot.pool_slot_id == session.pool_slot_id).first() if session.pool_slot_id else None)
    if not slot:
        raise ImportProblem(UNSENT_NOTE["no_slot"])
    if _still_sending(db, session.id):
        raise ImportProblem("The register you saved is still being sent to Club Organiser. Try again in a minute.")
    links = db.query(models.ClubOrganiserLink).all()
    if not links:
        raise ImportProblem("No swimmers are paired with Club Organiser yet. Pair them in Settings first.")

    site = site_factory(creds["username"], creds["password"], creds["club_no"], creds["section_no"])
    try:
        site.sign_in()
        session_no = f"{slot.co_slot_id},{session.date.isoformat()}"
        if session_no not in {s["session_no"] for s in site.sessions()}:
            raise ImportProblem("Club Organiser doesn't list that session. It may be too far back, or not on that day.")
        sheet = site.open_sheet(session_no)
    except StepFailed as exc:
        if exc.kind in ("credentials", "verification"):
            connection.mark_refused(db)         # never try the password again until reconnected
            raise ImportProblem("Club Organiser refused the saved login. Sign in again and the import carries on.", NEEDS_SIGN_IN)
        raise ImportProblem(exc.diagnosis, 502)
    finally:
        site.close()

    by_number = {l.co_user_id: l.swimmer_id for l in links}
    boxes, people = sheet["boxes"], sheet["people"]
    return {
        "session_id": session.id,
        "present": [by_number[n] for n, b in boxes.items() if n in by_number and b["ticked"]],
        "absent": [by_number[n] for n, b in boxes.items() if n in by_number and not b["ticked"]],
        # ticked there, but no swimmer here is paired with them: shown so the coach can sort it out
        "unknown": [people.get(n) or f"Club Organiser number {n}" for n, b in boxes.items()
                    if n not in by_number and b["ticked"]],
    }
