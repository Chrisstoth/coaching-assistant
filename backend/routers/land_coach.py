"""The land coach's own side (docs/design/swimmer-view.md, Land coaches).

Signed in with an invite link and a PIN. Every swimmer route goes through ``_link``,
which checks on every request that the swimmer and the coach still agree, so stopping
it works straight away. A land coach reads what helps them plan and writes only two
things: a session to do, and a goal to suggest. There is nowhere to send a message.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.auth_dep import land_coach_claims, land_coach_token
from backend.database import get_db
from backend.routers import me as M
from backend.services import current_notes
from backend.services import land_coaches as LC
from backend.services import swimmer_land as L
from backend.services import swimmer_notes as N
from backend.services import swimmer_side as side
from backend.services import terms
from backend.services.swimmer_load import weekly_load
from backend.services.training_load import HARD_DAY_METRES, HIGH_INTENSITY

router = APIRouter()

LOAD_WEEKS = 8
MAX_SUGGESTED = 5
WEEKS_EITHER_WAY = 26


# ---------------------------------------------------------------- signing in

class Invite(BaseModel):
    invite: str


class SignIn(Invite):
    pin: str
    confirm: Optional[str] = None     # the new PIN typed again, the first time


def _by_invite(db: DBSession, invite: str) -> Optional[models.LandCoach]:
    if not side.pilot_enabled():
        raise HTTPException(503, "The land coach side isn't switched on yet.")
    coach = db.query(models.LandCoach).filter(models.LandCoach.invite_hash == side.invite_hash(invite)).first()
    return coach if coach and coach.status != "revoked" else None


@router.post("/brand")
def brand_before_signing_in(body: Invite, db: DBSession = Depends(get_db)):
    """For the sign-in page. Only a link that still works gets an answer."""
    if not _by_invite(db, body.invite):
        raise HTTPException(404, "This link no longer works.")
    return M._club_brand(db)


@router.post("/sign-in")
def sign_in(body: SignIn, db: DBSession = Depends(get_db)):
    coach = _by_invite(db, body.invite)
    if not coach:
        raise HTTPException(401, "This link no longer works. Ask the club's coach, or the swimmer, for a new one.")
    if coach.status == "locked":
        raise HTTPException(423, "Too many wrong PINs. Ask the club's coach for a new link.")
    first_time = not coach.pin_hash
    if first_time:
        problem = side.pin_problem(body.pin)
        if problem:
            raise HTTPException(422, problem)
        if body.confirm is None:
            raise HTTPException(409, "new-pin")       # the screen asks for it again
        if body.confirm != body.pin:
            raise HTTPException(422, "Those two PINs don't match.")
        coach.pin_hash = side.hash_pin(body.pin)
    elif not side.check_pin(body.pin, coach.pin_hash):
        coach.failed_pins = (coach.failed_pins or 0) + 1
        left = side.MAX_FAILED_PINS - coach.failed_pins
        if left <= 0:
            coach.status = "locked"
        db.commit()
        raise HTTPException(401, "Wrong PIN." + (f" {left} more tries." if left > 0 else " This link is now locked."))
    coach.failed_pins, coach.last_seen = 0, N.now()
    db.commit()
    return {"token": land_coach_token(coach.id, coach.invite_hash), "first_time": first_time}


def current(claims: dict = Depends(land_coach_claims), db: DBSession = Depends(get_db)) -> models.LandCoach:
    if not side.pilot_enabled():
        raise HTTPException(503, "The land coach side is switched off.")
    coach = db.get(models.LandCoach, int(claims["land_coach_id"]))
    if not coach or coach.status != "active" or claims.get("link") != coach.invite_hash[:16]:
        raise HTTPException(401, "This sign-in no longer works.")
    seen = LC._aware(coach.last_seen)
    if not seen or datetime.now(timezone.utc) - seen > timedelta(minutes=5):
        coach.last_seen = N.now()
        db.commit()
    return coach


def ready(coach: models.LandCoach = Depends(current), db: DBSession = Depends(get_db)) -> models.LandCoach:
    if not terms.accepted(db, "land_coach", coach.id):
        raise HTTPException(403, "terms")
    return coach


@router.get("/status")
def status(coach: models.LandCoach = Depends(current), db: DBSession = Depends(get_db)):
    return {"name": coach.name, "terms_accepted": bool(terms.accepted(db, "land_coach", coach.id)), "brand": M._club_brand(db)}


@router.get("/terms")
def the_terms(coach: models.LandCoach = Depends(current)):
    return terms.text("land_coach")


class Accept(BaseModel):
    version: str


@router.post("/terms/accept")
def accept_terms(body: Accept, coach: models.LandCoach = Depends(current), db: DBSession = Depends(get_db)):
    if body.version != terms.VERSION:
        raise HTTPException(409, "The terms have changed. Close the app, open it again and read the new ones.")
    terms.accept(db, "land_coach", coach.id)
    return {"ok": True}


@router.post("/join")
def join(body: Invite, coach: models.LandCoach = Depends(ready), db: DBSession = Depends(get_db)):
    """Another swimmer's link, added to the sign-in they already have."""
    other = _by_invite(db, body.invite)
    if not other:
        raise HTTPException(404, "This link no longer works.")
    moved = LC.join(db, coach, other)
    db.commit()
    return {"added": moved}


# ---------------------------------------------------------------- their swimmers

def _allowed(db: DBSession, link: models.LandCoachLink, swimmer: Optional[models.Swimmer]) -> bool:
    """Agreed by everyone, still a current swimmer, and one who still has a sign-in: without
    one they'd have no way to stop it themselves."""
    return bool(swimmer and LC.link_on(link, swimmer) and side.eligibility(swimmer)[0] and db.query(
        models.SwimmerAccess.id).filter(models.SwimmerAccess.swimmer_id == swimmer.id,
                                        models.SwimmerAccess.status != "revoked").first())


def _link(db: DBSession, coach: models.LandCoach, swimmer_id: int) -> tuple:
    link = db.query(models.LandCoachLink).filter_by(land_coach_id=coach.id, swimmer_id=swimmer_id).first()
    swimmer = db.get(models.Swimmer, swimmer_id) if link else None
    if not link or not _allowed(db, link, swimmer):
        raise HTTPException(404, "You can't see this swimmer.")
    return link, swimmer


@router.get("/swimmers")
def swimmers(coach: models.LandCoach = Depends(ready), db: DBSession = Depends(get_db)):
    """Theirs, and a count of any still waiting (no names until it's agreed)."""
    out, waiting = [], 0
    for link in db.query(models.LandCoachLink).filter(
            models.LandCoachLink.land_coach_id == coach.id, models.LandCoachLink.swimmer_at.isnot(None)).all():
        sw = db.get(models.Swimmer, link.swimmer_id)
        if not _allowed(db, link, sw):
            waiting += 1
            continue
        sets = [s for s, _ in LC.sets_for(db, sw.id, [coach.id])]
        rows = LC.visible_rows(db, link)
        out.append({"id": sw.id, "name": sw.name, "squad": sw.squad,
                    "to_do": sum(1 for s in sets if s.status == "open"),
                    "last_logged": str(rows[0].date) if rows else None})
    return {"swimmers": sorted(out, key=lambda s: s["name"]), "waiting": waiting}


GOAL_FIELDS = ("id", "label", "detail", "by_when", "status", "kind", "target", "progress", "suggested_by", "created_at")


def _goals(db: DBSession, coach: models.LandCoach, swimmer_id: int, logs: list) -> list:
    """The swimmer's goals, without their own ratings and updates on them."""
    mine = {i for (i,) in db.query(models.SwimmerOwnGoal.id).filter(
        models.SwimmerOwnGoal.swimmer_id == swimmer_id, models.SwimmerOwnGoal.suggested_by == coach.id)}
    return [{**{k: g[k] for k in GOAL_FIELDS}, "mine": g["id"] in mine}
            for g in M.own_goals(db, swimmer_id, False, logs) if g["status"] != "dropped"]


def _weeks(db: DBSession, swimmer_id: int, rows: list, today: date) -> list:
    """Pool and land side by side, oldest first. Two figures: they're never added up."""
    land = {w["week"]: w for w in L.weeks(rows, today)}
    out = []
    for w in reversed(weekly_load(db, swimmer_id, LOAD_WEEKS, today)["weeks"]):
        mine = land.get(w["week"], {})
        out.append({"week": w["week"], "swims": w["sessions"], "metres": w["metres"],
                    "hard_metres": sum(w["zones"][z] for z in ("vo2", "anaerobic", "hvo")),
                    "land_sessions": mine.get("sessions", 0), "land_minutes": mine.get("minutes", 0),
                    "land_load": mine.get("load", 0)})
    return out


def _sets(db: DBSession, me: models.LandCoach, swimmer: models.Swimmer, rows: list) -> list:
    """What's set for them by any of their land coaches, with what they logged for it."""
    logged = {r.id: L.session_out(r) for r in rows}
    return [{**LC.set_out(s, c, logged.get(s.done_session_id)), "mine": c.id == me.id}
            for s, c in LC.sets_for(db, swimmer.id, [c.id for _, c in LC.active_for(db, swimmer)])]


@router.get("/swimmers/{swimmer_id}")
def one_swimmer(swimmer_id: int, coach: models.LandCoach = Depends(ready), db: DBSession = Depends(get_db)):
    link, sw = _link(db, coach, swimmer_id)
    today = date.today()
    rows = LC.visible_rows(db, link)
    logs = [(r.date, r.exercises) for r in rows]
    shown = set(link.shown_note_ids or [])
    targets = db.query(models.SwimmerTarget).filter(
        models.SwimmerTarget.swimmer_id == sw.id, models.SwimmerTarget.achieved.isnot(True)).order_by(
        models.SwimmerTarget.deadline, models.SwimmerTarget.id).all()
    return {
        "id": sw.id, "name": sw.name, "squad": sw.squad, "since": N.iso(link.swimmer_at),
        "goals": _goals(db, coach, sw.id, logs),
        "coach_goals": [M._coach_goal(t) for t in targets],
        "sets": _sets(db, coach, sw, rows),
        "log": [L.session_out(r) for r in rows[:L.LISTED]],
        "progress": L.progress(rows),
        "last_sets": L.last_sets(rows),
        "weeks": _weeks(db, sw.id, rows, today),
        "options": L.options(),
        # Only what the swimmer's coach picked for them to see
        "right_now": [{"kind": n.kind, "title": n.title, "impact": n.impact, "until": str(n.until) if n.until else None}
                      for n in current_notes.active_notes(db, [sw.id]) if n.id in shown],
    }


def _hard_metres(groups: list, number: Optional[int]) -> int:
    g = next((g for g in groups if g.group_number == number), None) or (groups[0] if len(groups) == 1 else None)
    volume = g.volume_breakdown if g and isinstance(g.volume_breakdown, dict) else {}
    return round(sum(float(volume.get(z) or 0) for z in HIGH_INTENSITY))


def _galas(db: DBSession, swimmer_id: int, first: date, last: date) -> list:
    """The galas they're entered for or say they're going to, with how much each matters to them."""
    plans = M.meet_plans(db, swimmer_id)
    out = []
    for m in M._season_meets(db, swimmer_id, first - timedelta(days=14), last, date.today()):
        plan = plans.get(m["id"]) or {}
        if (m["date_to"] or m["date"]) >= str(first) and (m["entered"] or m["swam"] or plan.get("going")):
            out.append({k: m[k] for k in ("id", "name", "date", "date_to", "location", "course", "when")}
                       | {"priority": plan.get("priority")})
    return out


@router.get("/swimmers/{swimmer_id}/week")
def week(swimmer_id: int, start: Optional[date] = None, coach: models.LandCoach = Depends(ready),
         db: DBSession = Depends(get_db)):
    """Pool, land and galas a day at a time: what a land session has to fit around."""
    from backend.routers.schedule import get_swimmer_slots
    link, sw = _link(db, coach, swimmer_id)
    today = date.today()
    this = today - timedelta(days=today.weekday())
    limit = timedelta(weeks=WEEKS_EITHER_WAY)
    start = min(max(start or this, this - limit), this + limit)
    monday = start - timedelta(days=start.weekday())
    sunday = monday + timedelta(days=6)

    me = M.Me(None, sw, preview=True)
    swims = [s for s in M._sessions_between(db, me, monday, sunday) if s.status != "cancelled"]
    entries = M._entries(db, sw.id, [s.id for s in swims])
    energy = LC.pool_energy(db, link, [s.id for s in swims])
    rows = LC.visible_rows(db, link)
    sets = _sets(db, coach, sw, rows)
    galas = _galas(db, sw.id, monday, sunday)
    usual = [s for s in get_swimmer_slots(sw.id, db) if s["attending"]]
    # A squad session that isn't out yet is known about, though not what's in it: the usual time stands for it
    days = []
    for i in range(7):
        day = monday + timedelta(days=i)
        pool = []
        for s in (s for s in swims if s.date == day):
            groups, entry = list(s.groups or []), entries.get(s.id)
            mine = side.my_group(s, groups, entry, sw.id)
            hard = _hard_metres(groups, mine)
            pool.append({"id": s.id, "title": s.title, "start_time": s.start_time, "end_time": s.end_time,
                         "metres": M._metres_for(groups, mine), "hard_metres": hard, "hard": hard >= HARD_DAY_METRES,
                         "attended": entry.attended if entry else None, "energy": energy.get(s.id)})
        out_already = {s.pool_slot_id for s in swims if s.date == day} | {
            s.start_time for s in swims if s.date == day}
        days.append({
            "date": str(day), "pool": pool,
            "usual": [{"time": s["time"], "end_time": s["end_time"]} for s in usual
                      if day >= today and s["day_of_week"] == i and s["id"] not in out_already and s["time"] not in out_already],
            "land": [L.session_out(r) for r in rows if r.date == day],
            "sets": [s for s in sets if s["date"] == str(day) and s["status"] == "open"],
            "galas": [g["name"] for g in galas if g["date"] <= str(day) <= (g["date_to"] or g["date"])],
        })
    return {"start": str(monday), "today": str(today), "days": days,
            "before": monday > this - limit, "after": monday + timedelta(days=7) <= this + limit}


@router.get("/swimmers/{swimmer_id}/sessions/{session_id}")
def one_swim(swimmer_id: int, session_id: int, coach: models.LandCoach = Depends(ready), db: DBSession = Depends(get_db)):
    """The sheet as the swimmer sees it: no names, no aims, no coach's notes."""
    _, sw = _link(db, coach, swimmer_id)
    me = M.Me(None, sw, preview=True)
    return {"session": M.one_session(session_id, me, db), "style": M.sheet_style(me, db)}


@router.get("/swimmers/{swimmer_id}/plan")
def season(swimmer_id: int, coach: models.LandCoach = Depends(ready), db: DBSession = Depends(get_db)):
    """The season as the swimmer sees it, with only the galas that are theirs."""
    _, sw = _link(db, coach, swimmer_id)
    today = date.today()
    plan = M.plan(M.Me(None, sw, preview=True), db)
    plan["meets"] = _galas(db, sw.id, today - timedelta(days=120), today + timedelta(days=365))
    return plan


# ---------------------------------------------------------------- setting a session

Day = date        # a field called "date" would hide the type from itself


class SetSession(BaseModel):
    date: Optional[Day] = None
    kind: str = "gym"
    title: Optional[str] = None
    minutes: Any = None
    exercises: List[Any] = []
    note: Optional[str] = None


class NewSets(SetSession):
    swimmer_ids: List[int]


def _own_set(db: DBSession, coach: models.LandCoach, set_id: int) -> tuple:
    row = db.get(models.LandSetSession, set_id)
    if not row or row.land_coach_id != coach.id:
        raise HTTPException(404, "Not found")
    _, swimmer = _link(db, coach, row.swimmer_id)
    if row.status != "open":
        raise HTTPException(409, "They've already done or skipped this one, so it stays as it is.")
    return row, swimmer


@router.post("/sets", status_code=201)
def add_sets(body: NewSets, coach: models.LandCoach = Depends(ready), db: DBSession = Depends(get_db)):
    """The same session for one swimmer or several of theirs. Each gets their own copy."""
    ids = list(dict.fromkeys(body.swimmer_ids))
    if not ids:
        raise HTTPException(422, "Pick who it's for.")
    found = [_link(db, coach, i)[1] for i in ids]
    values = LC.parse_set(body.model_dump())
    LC.check_words(db, coach, ids, *LC.set_words(values))
    for sw in found:
        waiting = db.query(models.LandSetSession).filter_by(land_coach_id=coach.id, swimmer_id=sw.id, status="open").count()
        if waiting >= LC.MAX_OPEN:
            raise HTTPException(422, f"{sw.name} has {waiting} sessions waiting already. Take some off first.")
        db.add(models.LandSetSession(land_coach_id=coach.id, swimmer_id=sw.id, **values))
        L.sync_plan(db, sw)
    db.commit()
    return {"set": len(found)}


@router.put("/sets/{set_id}")
def change_set(set_id: int, body: SetSession, coach: models.LandCoach = Depends(ready), db: DBSession = Depends(get_db)):
    row, swimmer = _own_set(db, coach, set_id)
    given = body.model_dump()
    same_day = given["date"] == row.date            # one whose day has gone by can still be corrected
    values = LC.parse_set({**given, "date": None} if same_day else given)
    LC.check_words(db, coach, [swimmer.id], *LC.set_words(values))
    for key, value in values.items():
        if key != "date" or not same_day:
            setattr(row, key, value)
    L.sync_plan(db, swimmer)
    db.commit()
    return {"ok": True}


@router.delete("/sets/{set_id}")
def delete_set(set_id: int, coach: models.LandCoach = Depends(ready), db: DBSession = Depends(get_db)):
    row, swimmer = _own_set(db, coach, set_id)
    db.delete(row)
    L.sync_plan(db, swimmer)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- suggesting a goal

class Suggestion(BaseModel):
    label: Optional[str] = None
    by_when: Optional[str] = None
    target: Optional[dict] = None


@router.post("/swimmers/{swimmer_id}/goals", status_code=201)
def suggest_goal(swimmer_id: int, body: Suggestion, coach: models.LandCoach = Depends(ready), db: DBSession = Depends(get_db)):
    """It's only a goal once the swimmer takes it on."""
    _, sw = _link(db, coach, swimmer_id)
    label, by_when = N.tidy(body.label, side.LABEL_LIMIT, "the goal"), N.tidy(body.by_when, 40, "by when")
    target = L.parse_target(body.target)
    if not label:
        raise HTTPException(422, "Write the goal first.")
    if db.query(models.SwimmerOwnGoal).filter_by(swimmer_id=sw.id, suggested_by=coach.id, status="suggested").count() >= MAX_SUGGESTED:
        raise HTTPException(422, f"{MAX_SUGGESTED} are waiting for an answer already.")
    LC.check_words(db, coach, [sw.id], label, by_when, target and target["name"])
    db.add(models.SwimmerOwnGoal(swimmer_id=sw.id, label=label, by_when=by_when, kind="land", target=target,
                                 status="suggested", suggested_by=coach.id))
    db.commit()
    return {"ok": True}


@router.delete("/swimmers/{swimmer_id}/goals/{goal_id}")
def withdraw_goal(swimmer_id: int, goal_id: int, coach: models.LandCoach = Depends(ready), db: DBSession = Depends(get_db)):
    _link(db, coach, swimmer_id)
    goal = db.get(models.SwimmerOwnGoal, goal_id)
    if not goal or goal.swimmer_id != swimmer_id or goal.suggested_by != coach.id or goal.status != "suggested":
        raise HTTPException(404, "They've already answered that one.")
    db.delete(goal)
    db.commit()
    return {"ok": True}
