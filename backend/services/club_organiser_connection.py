"""The coach's Club Organiser sign-in, kept encrypted so a saved register can be sent across.

The password is only stored after a real sign-in with it has worked. It is never
returned to a screen. If Club Organiser later refuses it, the connection is marked
"refused" and nothing signs in with it again until the coach reconnects, so a
changed password cannot lock the account with repeated wrong attempts.
"""

from __future__ import annotations

import base64
import hashlib
import os
from datetime import datetime, timezone
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import club_organiser as co
from backend.services.club_organiser import StepFailed
from backend.services.club_organiser_ticks import Site


class ConnectionError_(Exception):
    """Could not connect, in words the coach can read."""


def _fernet() -> Fernet:
    secret = os.getenv("CLUB_ORGANISER_KEY_SECRET") or os.getenv("SECRET_KEY")
    if not secret:
        raise ConnectionError_("The server has no SECRET_KEY set, so it cannot store a login safely.")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(("club-organiser:" + secret).encode()).digest()))


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> Optional[str]:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return None


def get(db: DBSession) -> Optional[models.ClubOrganiserConnection]:
    return db.query(models.ClubOrganiserConnection).order_by(models.ClubOrganiserConnection.id).first()


def status(db: DBSession) -> dict:
    row = get(db)
    if not row:
        return {"connected": False}
    return {"connected": True, "username": row.username, "status": row.status, "status_at": row.status_at,
            "club_no": row.club_no, "section_no": row.section_no}


def credentials(db: DBSession) -> Optional[dict]:
    """The stored sign-in, or None if there is none or it can no longer be read."""
    row = get(db)
    if not row:
        return None
    password = decrypt(row.password_encrypted)
    if password is None:
        return None
    return {"username": row.username, "password": password, "club_no": row.club_no,
            "section_no": row.section_no, "status": row.status}


def connect(db: DBSession, username: str, password: str, club_no: str, section_no: str,
            *, site_factory=Site) -> dict:
    """Sign in with these details and, only if that works, keep them."""
    site = site_factory(username, password, club_no, section_no)
    try:
        site.sign_in()
    except StepFailed as exc:
        raise ConnectionError_(exc.diagnosis) from exc
    finally:
        site.close()
    row = get(db)
    now = datetime.now(timezone.utc)
    if row:
        row.username, row.password_encrypted = username, encrypt(password)
        row.club_no, row.section_no, row.status, row.status_at = club_no, section_no, "ok", now
    else:
        db.add(models.ClubOrganiserConnection(
            username=username, password_encrypted=encrypt(password), club_no=club_no,
            section_no=section_no, status="ok", status_at=now))
    db.commit()
    return status(db)


def mark_refused(db: DBSession) -> None:
    row = get(db)
    if row and row.status != "refused":
        row.status, row.status_at = "refused", datetime.now(timezone.utc)
        db.commit()


def disconnect(db: DBSession) -> bool:
    count = db.query(models.ClubOrganiserConnection).delete()
    db.commit()
    return bool(count)
