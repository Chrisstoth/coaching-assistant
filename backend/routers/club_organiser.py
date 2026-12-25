"""The Club Organiser check (Settings > Club Organiser check).

Read-only. The username and password arrive for this one request, are used to
sign in, and are dropped: they are not saved, logged, or sent back.
"""

from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from backend.services import club_organiser

router = APIRouter()


class CheckIn(BaseModel):
    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=200, repr=False)
    club_no: str = Field(default=club_organiser.DEFAULT_CLUB_NO, max_length=12, pattern=r"^\d+$")
    section_no: str = Field(default=club_organiser.DEFAULT_SECTION_NO, max_length=12, pattern=r"^\d+$")
    session_no: Optional[str] = Field(default=None, max_length=40, pattern=r"^\d+,\d{4}-\d{2}-\d{2}$")


@router.post("/check")
def run_check(body: CheckIn):
    return club_organiser.run_check(
        body.username, body.password, body.club_no, body.section_no, body.session_no,
    )
