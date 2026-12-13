"""The job list and the week's round-up, for Home."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.database import get_db
from backend.services import jobs

router = APIRouter()


class JobIn(BaseModel):
    title: str
    owner: str = "coach"
    due: Optional[date] = None
    detail: Optional[str] = None


class JobUpdate(BaseModel):
    status: str
    note: Optional[str] = None


@router.get("")
def list_jobs(include_done: bool = False, db: DBSession = Depends(get_db)):
    rows = jobs.open_jobs(db)
    if include_done:
        rows += db.query(models.Job).filter(models.Job.status != "open") \
            .order_by(models.Job.done_at.desc()).limit(20).all()
    return [jobs.job_out(j) for j in rows]


@router.post("", status_code=201)
def create_job(body: JobIn, db: DBSession = Depends(get_db)):
    try:
        job = jobs.add_job(db, title=body.title, owner=body.owner, due=body.due, detail=body.detail,
                           added_by="coach")
    except jobs.JobError as exc:
        raise HTTPException(422, str(exc))
    return jobs.job_out(job)


@router.patch("/{job_id}")
def update_job(job_id: int, body: JobUpdate, db: DBSession = Depends(get_db)):
    try:
        job = jobs.finish_job(db, job_id, body.status, body.note)
    except jobs.JobError as exc:
        raise HTTPException(404 if "No such" in str(exc) else 422, str(exc))
    return jobs.job_out(job)


@router.get("/round-up")
def get_round_up(db: DBSession = Depends(get_db)):
    return jobs.round_up(db)
