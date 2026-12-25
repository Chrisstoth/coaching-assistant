"""The job list, and the week's round-up.

Jobs: anything said in passing that is for later - the coach's own reminders
and jobs for one of the staff. Putting something on the list changes no
records, so it needs no tick; ticking it off is one tap on Home.

The round-up: what needs doing this week, worked out by the app from its own
data (no AI): galas coming up and their loose ends, sessions to write or mark
ready, registers not taken, right-now notes, cards waiting, and open jobs.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models

OWNERS = ("coach", "physiologist", "analyst", "planner", "manager", "meets", "sessions", "land")


class JobError(ValueError):
    pass


def _day(value: Optional[date]) -> Optional[str]:
    return value.strftime("%a %d %b") if value else None


def job_out(job: models.Job) -> dict:
    from backend.services.staff_room import ROSTER
    owner = ROSTER.get(job.owner)
    return {
        "id": job.id, "title": job.title, "detail": job.detail, "owner": job.owner,
        "owner_label": owner.label if owner else "You",
        "due": job.due.isoformat() if job.due else None, "due_label": _day(job.due),
        "overdue": bool(job.due and job.due < date.today() and job.status == "open"),
        "status": job.status, "swimmer_ids": job.swimmer_ids or [],
        "meet_id": job.meet_id, "session_id": job.session_id, "added_by": job.added_by,
        "done_note": job.done_note,
        "created_at": job.created_at.isoformat() if job.created_at else None,
    }


def add_job(db: DBSession, *, title: str, owner: str = "coach", due: Optional[date] = None,
            detail: Optional[str] = None, swimmer_ids=None, meet_id=None, session_id=None,
            thread_id=None, added_by: Optional[str] = None) -> models.Job:
    title = (title or "").strip()
    if not title:
        raise JobError("A job needs a few words saying what it is")
    owner = owner if owner in OWNERS else "coach"
    same = db.query(models.Job).filter(models.Job.status == "open", models.Job.owner == owner).all()
    for job in same:
        if job.title.strip().lower() == title.lower():
            return job          # already on the list
    job = models.Job(title=title[:200], owner=owner, due=due, detail=(detail or None),
                     swimmer_ids=[int(i) for i in (swimmer_ids or []) if str(i).isdigit()] or None,
                     meet_id=meet_id, session_id=session_id, thread_id=thread_id, added_by=added_by)
    db.add(job)
    db.commit()
    return job


def finish_job(db: DBSession, job_id: int, status: str = "done", note: Optional[str] = None) -> models.Job:
    if status not in ("done", "dropped", "open"):
        raise JobError("A job is open, done or dropped")
    job = db.get(models.Job, int(job_id))
    if not job:
        raise JobError("No such job")
    job.status = status
    job.done_note = note or job.done_note
    job.done_at = datetime.now(timezone.utc) if status != "open" else None
    db.commit()
    return job


def open_jobs(db: DBSession, owner: Optional[str] = None) -> list:
    query = db.query(models.Job).filter(models.Job.status == "open")
    if owner:
        query = query.filter(models.Job.owner == owner)
    jobs = query.all()
    return sorted(jobs, key=lambda j: (j.due or date.max, j.created_at or datetime.min.replace(tzinfo=timezone.utc)))


def jobs_for_prompt(db: DBSession, role: str) -> str:
    """A member of staff's own open jobs, for them to pick up when relevant."""
    jobs = open_jobs(db, role)
    if not jobs:
        return ""
    lines = [f"- [job {j.id}] {j.title}" + (f" (due {_day(j.due)})" if j.due else "") for j in jobs[:10]]
    return ("YOUR JOBS ON THE LIST (bring one up when it is relevant, turn it into a card when you can, and "
            "finish_job when it is done):\n" + "\n".join(lines))


# ---------------------------------------------------------------------------
# The round-up
# ---------------------------------------------------------------------------

def round_up(db: DBSession, today: Optional[date] = None) -> dict:
    from backend.services import current_notes, gala_tools

    today = today or date.today()
    week_end = today + timedelta(days=7)

    galas = []
    meets = db.query(models.Meet).filter(models.Meet.date >= today,
                                         models.Meet.date <= today + timedelta(days=21)).order_by(models.Meet.date).all()
    for meet in meets:
        sheet = gala_tools.day_sheet(meet, db)
        clashes = gala_tools.clashes(meet, db)["clashes"] if sheet["has_timetable"] else []
        loose = []
        if not sheet["race_count"]:
            loose.append("nobody entered yet")
        if not sheet["has_timetable"]:
            loose.append("no timetable yet")
        elif sheet["not_on_timetable"]:
            loose.append(f"{len(sheet['not_on_timetable'])} races not on the timetable")
        if clashes:
            loose.append(f"{len(clashes)} tight turnaround{'s' if len(clashes) != 1 else ''}")
        galas.append({"id": meet.id, "name": meet.name, "date": _day(meet.date),
                      "days_away": (meet.date - today).days, "swimmers": sheet["swimmer_count"],
                      "races": sheet["race_count"], "loose_ends": loose})

    sessions = db.query(models.Session).filter(
        models.Session.date >= today, models.Session.date <= week_end,
        models.Session.status != "cancelled").order_by(models.Session.date, models.Session.start_time).all()
    to_write, to_ready = [], []
    from backend.services import session_builder
    for s in sessions:
        try:
            builder = session_builder.builder_for(db, s)
            written = any((b.get("items") or []) for b in builder.get("blocks") or [])
        except Exception:  # noqa: BLE001 - an odd old session should not stop the round-up
            written = bool(s.groups)
        item = {"id": s.id, "when": f"{_day(s.date)} {s.start_time or ''}".strip(), "squad": s.squad}
        if not written:
            to_write.append(item)
        elif not s.plan_ready_at:
            to_ready.append(item)

    recent = db.query(models.Session).filter(
        models.Session.date < today, models.Session.date >= today - timedelta(days=7),
        models.Session.status != "cancelled", models.Session.taken_by_other.isnot(True)).all()
    no_register = []
    for s in sorted(recent, key=lambda s: (s.date, s.start_time or "")):
        if not any(e.attended is not None for e in s.entries):
            no_register.append({"id": s.id, "when": f"{_day(s.date)} {s.start_time or ''}".strip(), "squad": s.squad})

    active = [s.id for s in db.query(models.Swimmer).filter(models.Swimmer.active == True).all()]  # noqa: E712
    notes = current_notes.active_notes(db, active) if active else []
    waiting = db.query(models.StaffNote).filter(models.StaffNote.action_status == "proposed",
                                                models.StaffNote.status == "open").count()
    jobs = [job_out(j) for j in open_jobs(db)]
    return {
        "today": _day(today),
        "galas": galas,
        "sessions_to_write": to_write,
        "sessions_to_mark_ready": to_ready,
        "registers_not_taken": no_register,
        "right_now": [{"swimmer": n.swimmer.name if n.swimmer else None, "title": n.title, "kind": n.kind}
                      for n in notes],
        "cards_waiting": waiting,
        "jobs": jobs,
    }


# ---------------------------------------------------------------------------
# Tools for the staff
# ---------------------------------------------------------------------------

ADD_JOB = {
    "name": "add_job",
    "description": (
        "Put something on the job list so it isn't lost - the coach's own reminder ('remind me to email the "
        "parents') or a job for one of the staff ('Rhys: county relay entries, due Friday'). It changes no "
        "records, so it goes straight on; say 'on the list'. Do not use it for something you can propose now."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "A few words: what needs doing."},
            "owner": {"type": "string", "enum": list(OWNERS), "description": "coach, or the role it belongs to."},
            "due": {"type": "string", "description": "YYYY-MM-DD or omit."},
            "detail": {"type": "string"},
            "swimmer_ids": {"type": "array", "items": {"type": "integer"}},
            "meet_id": {"type": "integer"},
        },
        "required": ["title", "owner"],
    },
}

FINISH_JOB = {
    "name": "finish_job",
    "description": "Tick a job off the list (done) or drop it, when the coach says it is done or no longer needed.",
    "input_schema": {
        "type": "object",
        "properties": {
            "job_id": {"type": "integer"},
            "status": {"type": "string", "enum": ["done", "dropped"]},
            "note": {"type": "string"},
        },
        "required": ["job_id"],
    },
}

GET_ROUND_UP = {
    "name": "get_round_up",
    "description": (
        "The week's round-up, worked out by the app: galas in the next three weeks and their loose ends, "
        "sessions to write or mark ready this week, registers not taken, right-now notes, cards waiting "
        "for a tick, and every open job on the list (with ids). Use for 'what's on this week', 'what have "
        "I forgotten', 'what's on my list'."
    ),
    "input_schema": {"type": "object", "properties": {}, "required": []},
}
