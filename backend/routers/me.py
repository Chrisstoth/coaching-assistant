"""The swimmer side: a swimmer's own training, read-only, and goals of their own.

Signed in with an invite link and a PIN (POST /me/sign-in). Every other route
needs a swimmer token whose access row is still active, and the rules page
accepted. Nothing here lets a coach and a swimmer message each other: the only
free text is the swimmer's own goals and goal updates, and text that reads like a
message is held back (services/swimmer_side.message_check).
"""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession, selectinload

from backend import models
from backend.auth_dep import swimmer_claims, swimmer_token
from backend.database import get_db
from backend.services.goals import kind_of as goal_kind
from backend.services import season_planner
from backend.services import swimmer_land
from backend.services import swimmer_overview as ov
from backend.services import swimmer_side as side
from backend.services import terms
from backend.services.swimmer_load import _clock, weekly_load

router = APIRouter()


# ---------------------------------------------------------------- signing in

class SignIn(BaseModel):
    invite: str
    pin: str
    confirm: Optional[str] = None     # the new PIN typed again, the first time


def _minutes_now() -> int:
    """Minutes past midnight now, at the pool."""
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("Europe/London"))
    except Exception:  # noqa: BLE001 - no time zone data: the server's clock will do
        now = datetime.now()
    return now.hour * 60 + now.minute


def _still_to_come(s: models.Session, today: date, now: int) -> bool:
    """Later than today, or today and not finished yet ("7:30" and "07:30" both read)."""
    if s.date > today:
        return True
    end = _clock(s.end_time) if s.end_time else _clock(s.start_time)
    return end is None or end > now


@router.post("/sign-in")
def sign_in(body: SignIn, db: DBSession = Depends(get_db)):
    if not side.pilot_enabled():
        raise HTTPException(503, "The swimmer side isn't switched on yet.")
    access = db.query(models.SwimmerAccess).filter(
        models.SwimmerAccess.invite_hash == side.invite_hash(body.invite)).first()
    if not access or access.status == "revoked":
        raise HTTPException(401, "This link no longer works. Ask your coach for a new one at a session.")
    if access.status == "locked":
        raise HTTPException(423, "Too many wrong PINs. Ask your coach for a new link at a session.")
    swimmer = db.get(models.Swimmer, access.swimmer_id)
    ok, reason = side.eligibility(swimmer) if swimmer else (False, "No swimmer")
    if not ok:
        raise HTTPException(403, reason)

    first_time = not access.pin_hash
    if first_time:
        problem = side.pin_problem(body.pin)
        if problem:
            raise HTTPException(422, problem)
        if body.confirm is None:
            raise HTTPException(409, "new-pin")       # the screen asks for it again
        if body.confirm != body.pin:
            raise HTTPException(422, "Those two PINs don't match.")
        access.pin_hash = side.hash_pin(body.pin)
    elif not side.check_pin(body.pin, access.pin_hash):
        access.failed_pins = (access.failed_pins or 0) + 1
        left = side.MAX_FAILED_PINS - access.failed_pins
        if left <= 0:
            access.status = "locked"
        db.commit()
        raise HTTPException(401, "Wrong PIN." + (f" {left} more tries." if left > 0 else " This link is now locked."))
    access.failed_pins = 0
    access.last_seen = datetime.now(timezone.utc)
    db.commit()
    return {"token": swimmer_token(swimmer.id, access.id), "first_time": first_time}


class Me:
    def __init__(self, access: Optional[models.SwimmerAccess], swimmer: models.Swimmer, preview: bool = False):
        self.access = access
        self.swimmer = swimmer
        self.preview = preview      # the coach looking, read-only: no access row, no rules, no writes


def current(claims: dict = Depends(swimmer_claims), db: DBSession = Depends(get_db)) -> Me:
    """The signed-in swimmer, checked against the database on every request so a
    revoked link stops working straight away."""
    if claims.get("preview"):
        swimmer = db.get(models.Swimmer, int(claims["swimmer_id"]))
        if not swimmer:
            raise HTTPException(401, "This preview no longer works.")
        return Me(None, swimmer, preview=True)
    if not side.pilot_enabled():
        raise HTTPException(503, "The swimmer side is switched off.")
    access = db.get(models.SwimmerAccess, int(claims["access_id"]))
    if not access or access.status != "active" or access.swimmer_id != int(claims["swimmer_id"]):
        raise HTTPException(401, "This sign-in no longer works.")
    swimmer = db.get(models.Swimmer, access.swimmer_id)
    ok, _ = side.eligibility(swimmer) if swimmer else (False, None)
    if not ok:
        raise HTTPException(401, "This sign-in no longer works.")
    now = datetime.now(timezone.utc)
    seen = access.last_seen
    if seen is not None and seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)
    if not seen or now - seen > timedelta(minutes=5):
        access.last_seen = now
        db.commit()
    return Me(access, swimmer)


def _rules_accepted(db: DBSession, access_id: int) -> bool:
    return db.query(models.SwimmerRulesAcceptance).filter_by(
        access_id=access_id, version=side.RULES_VERSION).first() is not None


def ready(me: Me = Depends(current), db: DBSession = Depends(get_db)) -> Me:
    if not me.preview and not _rules_accepted(db, me.access.id):
        raise HTTPException(403, "rules")
    return me


def writer(me: Me = Depends(ready)) -> Me:
    """Changes are the swimmer's own: the coach's preview can look but not touch."""
    if me.preview:
        raise HTTPException(403, "This is the coach's preview: it's read-only.")
    return me


def _club_brand(db: DBSession) -> dict:
    """The club's name, logo and colour, as the coach set them, and nothing else."""
    row = db.query(models.SessionPresentationSettings).first()
    return {"club_name": (row.club_name or "") if row else "", "logo_data_url": row.logo_data_url if row else None,
            "club_colour": row.club_colour if row else None}


@router.get("/brand")
def brand(me: Me = Depends(current), db: DBSession = Depends(get_db)):
    return _club_brand(db)


class Invite(BaseModel):
    invite: str


@router.post("/brand")
def brand_before_signing_in(body: Invite, db: DBSession = Depends(get_db)):
    """For the sign-in page. Only a link that still works gets an answer."""
    if not side.pilot_enabled():
        raise HTTPException(503, "The swimmer side isn't switched on yet.")
    access = db.query(models.SwimmerAccess).filter(
        models.SwimmerAccess.invite_hash == side.invite_hash(body.invite)).first()
    if not access or access.status == "revoked":
        raise HTTPException(404, "This link no longer works.")
    return _club_brand(db)


@router.get("/status")
def status(me: Me = Depends(current), db: DBSession = Depends(get_db)):
    return {
        "first_name": (me.swimmer.name or "").split(" ")[0],
        "squad": me.swimmer.squad,
        "rules_version": side.RULES_VERSION,
        "rules_accepted": me.preview or _rules_accepted(db, me.access.id),
        "preview": me.preview,
    }


@router.get("/terms")
def the_terms(me: Me = Depends(current), db: DBSession = Depends(get_db)):
    return {**terms.text("swimmer"), "accepted": me.preview or _rules_accepted(db, me.access.id)}


class Accept(BaseModel):
    version: str


@router.post("/rules/accept")
def accept_rules(body: Accept, me: Me = Depends(current), db: DBSession = Depends(get_db)):
    if me.preview:
        return {"ok": True}
    if body.version != side.RULES_VERSION:
        raise HTTPException(409, "The terms have changed. Close the app, open it again and read the new ones.")
    if not _rules_accepted(db, me.access.id):
        db.add(models.SwimmerRulesAcceptance(access_id=me.access.id, version=body.version))
        db.commit()
    return {"ok": True}


@router.post("/sign-out")
def sign_out(me: Me = Depends(current)):
    return {"ok": True}


# ---------------------------------------------------------------- sessions

def _sessions_between(db: DBSession, me: Me, first: date, last: date) -> list:
    today = date.today()
    rows = (
        db.query(models.Session)
        .options(selectinload(models.Session.groups).selectinload(models.SessionGroup.sub_groups))
        .filter(models.Session.date >= first, models.Session.date <= last)
        .order_by(models.Session.date, models.Session.start_time)
        .all()
    )
    return [s for s in rows if side.session_visible(s, me.swimmer, today)]


def _entries(db: DBSession, swimmer_id: int, session_ids: list) -> dict:
    if not session_ids:
        return {}
    return {e.session_id: e for e in db.query(models.SessionEntry).filter(
        models.SessionEntry.swimmer_id == swimmer_id, models.SessionEntry.session_id.in_(session_ids))}


def _sheet_for(me: Me, s: models.Session, entry) -> dict:
    groups = list(s.groups or [])
    return {
        **side.session_sheet(s, groups),
        "my_group": side.my_group(s, groups, entry, me.swimmer.id),
        "attended": entry.attended if entry else None,
    }


@router.get("/sessions")
def sessions(day: Optional[date] = None, me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    """A day's sessions for the swimmer's squad, every group (openness), plus the
    nearby days that have any, to step through."""
    day = day or date.today()
    nearby = _sessions_between(db, me, day - timedelta(days=21), day + timedelta(days=21))
    todays = [s for s in nearby if s.date == day]
    entries = _entries(db, me.swimmer.id, [s.id for s in todays])
    return {
        "day": str(day),
        "sessions": [_sheet_for(me, s, entries.get(s.id)) for s in todays],
        "days": sorted({str(s.date) for s in nearby}),
    }


@router.get("/session-list")
def session_list(before: Optional[date] = None, me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    """The squad's sessions as cards, newest first: the next two weeks and the four
    before ``before`` (today by default). Open one for its sheet."""
    today = date.today()
    last = before or today + timedelta(days=14)
    first = (before or today) - timedelta(days=28)
    rows = _sessions_between(db, me, first, last)
    if before:
        rows = [s for s in rows if s.date < before]
    entries = _entries(db, me.swimmer.id, [s.id for s in rows])
    cards = []
    for s in reversed(rows):
        entry = entries.get(s.id)
        groups = list(s.groups or [])
        mine = side.my_group(s, groups, entry, me.swimmer.id)
        cards.append({
            "id": s.id, "date": str(s.date), "start_time": s.start_time, "end_time": s.end_time,
            "title": s.title, "status": s.status, "ready": bool(s.plan_ready_at), "my_group": mine,
            "attended": entry.attended if entry else None,
            "metres": _metres_for(groups, mine),
            "has_builder": bool(s.builder),
        })
    older = db.query(models.Session.id).filter(models.Session.date < first).first()
    return {"sessions": cards, "today": str(today), "more_before": str(first) if older else None}


def _metres_for(groups: list, number: Optional[int]) -> Optional[int]:
    g = next((g for g in groups if g.group_number == number), None) or (groups[0] if len(groups) == 1 else None)
    total = sum((g.volume_breakdown or {}).values()) if g and isinstance(g.volume_breakdown, dict) else 0
    return round(total) or None


def _visible_session(db: DBSession, me: Me, session_id: int) -> models.Session:
    s = (db.query(models.Session)
         .options(selectinload(models.Session.groups).selectinload(models.SessionGroup.sub_groups))
         .filter(models.Session.id == session_id).first())
    if not s or not side.session_visible(s, me.swimmer, date.today()):
        raise HTTPException(404, "That session isn't one you can see.")
    return s


@router.get("/sessions/{session_id}")
def one_session(session_id: int, me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    s = _visible_session(db, me, session_id)
    return _sheet_for(me, s, _entries(db, me.swimmer.id, [s.id]).get(s.id))


@router.get("/sessions/{session_id}/pdf")
def session_pdf(session_id: int, me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    """What the coach's PDF button is made from, so the swimmer gets the same sheet the
    coach exports and prints (one per group): only who is in each group is left out.
    my_group_id is their group's sheet; null means the whole session."""
    from backend.services import session_builder as B
    from backend.services import session_notation as SN
    s = _visible_session(db, me, session_id)
    if not s.builder and not s.groups:
        raise HTTPException(404, "This session has no written plan yet.")
    full = B.payload(db, s)
    sheet = side.pdf_builder(full["session"])
    number = side.my_group(s, list(s.groups or []), _entries(db, me.swimmer.id, [s.id]).get(s.id), me.swimmer.id)
    groups = SN.session_groups(sheet)
    mine = groups[number - 1].get("id") if number and len(groups) >= number and len(groups) > 1 else None
    return {
        "id": s.id,
        "my_group_id": mine,
        "session": sheet,
        "squad": full["squad"],
        "club": full["club"],
        "effort_scale": full["effort_scale"],
        "custom_scales": full["custom_scales"],
    }


@router.get("/attendance")
def attendance(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    """The same attendance figures the coach sees on the swimmer's page."""
    from backend.services.claude_service import build_attendance_stats
    return build_attendance_stats(me.swimmer.id, db)


@router.get("/attendance-timeline")
def attendance_timeline(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    """Their season day by day: the pool register, all of their own land log, and their galas with the
    grade they gave each. A coach's preview sees no land, as everywhere else on the land side."""
    from backend.services import attendance_timeline as timeline
    land = None if me.preview else [{"date": r.date, "part": r.part, "kind": r.kind, "minutes": r.minutes}
                                    for r in swimmer_land.rows_for(db, me.swimmer.id)]
    return timeline.build(db, me.swimmer.id, land=land, own_plans=meet_plans(db, me.swimmer.id))


@router.get("/sheet-style")
def sheet_style(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    """The club's branding and intensity names, so the sheet looks as the coach's does."""
    from backend.routers.session_presentation import _settings_out
    out = _settings_out(db.query(models.SessionPresentationSettings).first())
    return {k: out.get(k) for k in ("club_name", "logo_data_url", "club_colour", "terminology_name", "terminology_levels")}


# ---------------------------------------------------------------- load

def _load_session(row: dict) -> dict:
    return {k: row.get(k) for k in ("session_id", "date", "start_time", "title", "metres", "minutes",
                                    "metres_per_hour", "zones", "uw_focus", "estimated")}


@router.get("/load")
def load(weeks: int = 4, me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    data = weekly_load(db, me.swimmer.id, max(1, min(weeks, 26)))
    return {"weeks": [
        {"week": w["week"], "sessions": w["sessions"], "metres": w["metres"], "zones": w["zones"],
         "metres_per_hour": w.get("metres_per_hour"), "uw_focus": w.get("uw_focus"),
         "without_distance": w.get("without_distance"),
         "session_list": [_load_session(r) for r in w["session_list"]]}
        for w in data["weeks"]
    ]}


# ---------------------------------------------------------------- times and meets

TIME_FIELDS = ("id", "meet_id", "event", "stroke", "course", "distance", "time_seconds", "date", "meet", "venue", "level", "round",
               "splits", "wa_points")


def _race(t: models.SwimTime) -> tuple:
    """('100 Freestyle', 'LCM') however the import spelled it, as the coach's side
    reads it, so one event isn't split across spellings ('50 100 Freestyle L')."""
    from backend.services.target_times import course_of, race_event
    distance, stroke = race_event(t)
    return (f"{distance} {stroke}" if distance and stroke else None), course_of(t)


def _time_row(t: models.SwimTime) -> dict:
    row = {k: getattr(t, k) for k in TIME_FIELDS}
    row["date"] = str(t.date) if t.date else None
    race, course = _race(t)
    row["race"], row["race_course"] = race, course
    row["event_name"] = " ".join(x for x in (race or t.event, course) if x)
    from backend.routers.swimmers import lanewatch_race_url
    row["lanewatch_url"] = lanewatch_race_url(t)
    row["lanewatch_log_id"] = t.lanewatch_log_id if row["lanewatch_url"] else None
    return row


@router.get("/times")
def times(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    rows = db.query(models.SwimTime).filter(models.SwimTime.swimmer_id == me.swimmer.id).order_by(
        models.SwimTime.date.desc()).all()
    return {"times": [_time_row(t) for t in rows], "target_events": me.swimmer.target_events or []}


def _round_rank(t: models.SwimTime) -> int:
    """Heats before semis before finals, for swims on the same day."""
    r = (t.round or "").strip().upper()
    if r in ("H", "HEAT", "HEATS", "P", "PRELIM", "PRELIMS"):
        return 0
    if r in ("S", "SF", "SEMI", "SEMIS", "SEMI-FINAL", "SEMI FINAL"):
        return 1
    if r.startswith("F") or r in ("A", "B", "C"):
        return 2
    return 0


def _swum_before(x: models.SwimTime, t: models.SwimTime) -> bool:
    if x.id == t.id or not x.date or not t.date:
        return False
    return x.date < t.date or (x.date == t.date and _round_rank(x) < _round_rank(t))


def _last_meet(db: DBSession, swimmer_id: int) -> Optional[dict]:
    swims = db.query(models.SwimTime).filter(
        models.SwimTime.swimmer_id == swimmer_id, models.SwimTime.date.isnot(None)).order_by(models.SwimTime.date).all()
    if not swims:
        return None
    latest = swims[-1]
    same = [t for t in swims if (t.meet_id and t.meet_id == latest.meet_id)
            or (not latest.meet_id and t.meet == latest.meet and abs((t.date - latest.date).days) <= 4)]
    out = []
    for t in sorted(same, key=lambda t: (t.date, _round_rank(t), t.id)):
        race = _race(t)
        if not race[0] or not race[1] or not t.time_seconds:
            # No pool length (or no race) means nothing fair to compare it with
            out.append({**_time_row(t), "pb": None, "vs_best": None})
            continue
        before = [x.time_seconds for x in swims if x.time_seconds and _race(x) == race and _swum_before(x, t)]
        best = min(before) if before else None
        out.append({**_time_row(t), "pb": best is None or t.time_seconds < best,
                    "vs_best": round(t.time_seconds - best, 2) if best is not None else None})
    first = min(t.date for t in same)
    return {"id": latest.meet_id, "name": latest.meet or "Meet", "date": str(first), "date_to": str(latest.date), "swims": out}


def _meet_entries(db: DBSession, swimmer_id: int, first: date, last: Optional[date] = None) -> list:
    q = (db.query(models.MeetEntry, models.Meet)
         .join(models.Meet, models.MeetEntry.meet_id == models.Meet.id)
         .filter(models.MeetEntry.swimmer_id == swimmer_id, models.Meet.date >= first))
    if last:
        q = q.filter(models.Meet.date <= last)
    meets = {}
    for entry, meet in q.order_by(models.Meet.date).all():
        m = meets.setdefault(meet.id, {"id": meet.id, "name": meet.name, "date": str(meet.date),
                                       "date_to": str(meet.date_to) if meet.date_to else None,
                                       "location": meet.location, "course": meet.course, "entries": []})
        ev = entry.meet_event
        ms = ev.meet_session if ev else None
        m["entries"].append({
            "event": entry.event_name, "entry_time": entry.entry_time,
            "event_number": ev.event_number if ev else None,
            "session": ms.name if ms else None, "session_date": str(ms.date) if ms and ms.date else None,
            "warm_up": ms.warm_up_time if ms else None, "start": ms.start_time if ms else None,
        })
    return list(meets.values())


@router.get("/home")
def home(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    today = date.today()
    sw = me.swimmer
    now = _minutes_now()
    ahead = [s for s in _sessions_between(db, me, today, today + timedelta(days=14))
             if s.status != "cancelled" and _still_to_come(s, today, now)]
    nxt = ahead[0] if ahead else None
    entry = _entries(db, sw.id, [nxt.id]).get(nxt.id) if nxt else None

    week = weekly_load(db, sw.id, 1)["weeks"][0]
    start = date.fromisoformat(week["week"])
    marked = db.query(models.SessionEntry, models.Session).join(
        models.Session, models.SessionEntry.session_id == models.Session.id).filter(
        models.SessionEntry.swimmer_id == sw.id, models.SessionEntry.attended.isnot(None),
        models.Session.date >= today - timedelta(days=27), models.Session.date <= today,
        models.Session.status != "cancelled", models.Session.extra_session.is_(False)).all()
    upcoming = _meet_entries(db, sw.id, today)
    return {
        "first_name": (sw.name or "").split(" ")[0],
        "squad": sw.squad,
        "next_session": {
            "id": nxt.id, "date": str(nxt.date), "start_time": nxt.start_time, "end_time": nxt.end_time,
            "title": nxt.title, "ready": bool(nxt.plan_ready_at),
            "my_group": side.my_group(nxt, list(nxt.groups or []), entry, sw.id),
        } if nxt else None,
        "this_week": {"week": week["week"], "sessions": week["sessions"], "metres": week["metres"], "zones": week["zones"]},
        "attendance": {
            "this_week": {"in": sum(1 for e, s in marked if e.attended and s.date >= start),
                          "of": sum(1 for e, s in marked if s.date >= start)},
            "four_weeks": {"in": sum(1 for e, _ in marked if e.attended), "of": len(marked)},
        },
        "last_meet": _last_meet(db, sw.id),
        "next_meet": upcoming[0] if upcoming else None,
        "meets_ahead": upcoming[:4],
        "week_key": ov.week_key(db, sw, today),
        "week_sessions": _week_sessions(db, me, start),
        "to_assess": _to_assess(db, me, today, now),
    }


def _to_assess(db: DBSession, me: Me, today: date, now: int) -> list:
    """The last ten days' sessions, newest first, that have started, for "Assess a
    session": whether they were in, and their own last assessment of it."""
    rows = [s for s in _sessions_between(db, me, today - timedelta(days=10), today)
            if s.status != "cancelled" and (s.date < today or not _still_to_come(s, today, now))]
    entries = _entries(db, me.swimmer.id, [s.id for s in rows])
    keys = [f"session:{s.id}" for s in rows]
    done = {}
    if keys:
        q = db.query(models.SwimmerNote).filter(models.SwimmerNote.swimmer_id == me.swimmer.id,
                                                models.SwimmerNote.deleted_at.is_(None),
                                                models.SwimmerNote.subject_key.in_(keys))
        for n in q.order_by(models.SwimmerNote.id):
            if n.ratings:
                done[n.subject_key] = {"id": n.id, "ratings": n.ratings, "text": n.text, "private": n.private}
    out = []
    for s in reversed(rows):
        entry = entries.get(s.id)
        out.append({"id": s.id, "date": str(s.date), "start_time": s.start_time, "title": s.title,
                    "attended": entry.attended if entry else None, "assessment": done.get(f"session:{s.id}")})
    return out


def _week_sessions(db: DBSession, me: Me, monday: date) -> list:
    """This week's sessions as the squad sees them: ready or swum, with the swimmer's group."""
    rows = [s for s in _sessions_between(db, me, monday, monday + timedelta(days=6)) if s.status != "cancelled"]
    entries = _entries(db, me.swimmer.id, [s.id for s in rows])
    out = []
    for s in rows:
        groups = list(s.groups or [])
        entry = entries.get(s.id)
        mine = side.my_group(s, groups, entry, me.swimmer.id)
        out.append({"id": s.id, "date": str(s.date), "start_time": s.start_time, "title": s.title,
                    "ready": bool(s.plan_ready_at), "my_group": mine, "metres": _metres_for(groups, mine),
                    "attended": entry.attended if entry else None})
    return out


def meet_plans(db: DBSession, swimmer_id: int) -> dict:
    """The galas the swimmer put themselves down for. Also read, read-only, by the
    coach's swimmer page (swimmer_access), never by the staff."""
    return {p.meet_id: {"going": bool(p.going), "priority": p.priority, "events": list(p.events or [])}
            for p in db.query(models.SwimmerMeetPlan).filter(models.SwimmerMeetPlan.swimmer_id == swimmer_id)}


def _programme(db: DBSession, meet_ids: list, gender: Optional[str]) -> dict:
    """Each gala's events from its timetable, where there is one: "100 Freestyle"."""
    out: dict = {}
    if not meet_ids:
        return out
    for e in db.query(models.MeetEvent).filter(models.MeetEvent.meet_id.in_(meet_ids)):
        word = (e.gender or "").strip().lower()
        g = "F" if word in ("f", "w", "g", "girls", "female", "females", "women", "ladies") else \
            "M" if word in ("m", "b", "boys", "male", "males", "men") else None
        if gender and g and g != gender.upper():
            continue
        name = " ".join(w.capitalize() if not w[:1].isdigit() else w for w in (e.canonical_event or "").split())
        if name and name not in out.setdefault(e.meet_id, []):
            out[e.meet_id].append(name)
    return out


@router.get("/meets")
def meets(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    """Galas over the next six months, as the coach's Racing tab shows them, with the
    ones the swimmer says they're going to (their priority and events), and each
    gala's events where its timetable is in."""
    mine = {g.meet_id for g in db.query(models.SwimmerOwnGoal).filter(
        models.SwimmerOwnGoal.swimmer_id == me.swimmer.id, models.SwimmerOwnGoal.kind == "meet",
        models.SwimmerOwnGoal.status == "active", models.SwimmerOwnGoal.meet_id.isnot(None))}
    cal = ov.racing_calendar(db, me.swimmer.id, own_targets=mine, own_plans=meet_plans(db, me.swimmer.id))
    programme = _programme(db, [m["id"] for m in cal], me.swimmer.gender)
    for m in cal:
        m["programme"] = programme.get(m["id"], [])
    return {"meets": cal}


class MeetPlan(BaseModel):
    going: bool = True
    priority: Optional[str] = None
    events: list[str] = []


@router.put("/meets/{meet_id}/plan")
def set_meet_plan(meet_id: int, body: MeetPlan, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    """Tick a gala they'll be at, how much it matters to them, and what they'll swim."""
    if not db.get(models.Meet, meet_id):
        raise HTTPException(404, "Gala not found")
    priority = (body.priority or "").strip().upper() or None
    if priority not in (None, "A", "B", "C"):
        raise HTTPException(422, "Priority is A, B or C.")
    events = []
    for e in body.events[:20]:
        e = " ".join(str(e or "").split())[:40]
        if e and e not in events:
            events.append(e)
    plan = db.query(models.SwimmerMeetPlan).filter(models.SwimmerMeetPlan.swimmer_id == me.swimmer.id,
                                                   models.SwimmerMeetPlan.meet_id == meet_id).first()
    if not body.going and not priority and not events:
        if plan:
            db.delete(plan)
    else:
        if not plan:
            plan = models.SwimmerMeetPlan(swimmer_id=me.swimmer.id, meet_id=meet_id)
            db.add(plan)
        plan.going, plan.priority, plan.events = body.going, priority, events
    db.commit()
    return {"plan": meet_plans(db, me.swimmer.id).get(meet_id)}


@router.get("/slots")
def my_slots(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    """The squad's weekly timetable and which sessions they usually come to (the same
    list as the coach's "Usual sessions")."""
    from backend.routers.schedule import get_swimmer_slots
    return {"slots": get_swimmer_slots(me.swimmer.id, db)}


class Slots(BaseModel):
    slot_ids: list[int]


@router.put("/slots")
def set_my_slots(body: Slots, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    from backend.routers.schedule import get_swimmer_slots, set_swimmer_slots
    known = {s["id"] for s in get_swimmer_slots(me.swimmer.id, db)}
    set_swimmer_slots(me.swimmer.id, [i for i in dict.fromkeys(body.slot_ids) if i in known], db)
    return {"slots": get_swimmer_slots(me.swimmer.id, db)}


# ---------------------------------------------------------------- season plan

@router.get("/plan")
def plan(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    """The season plan with only the swimmer's own line: each week's block, focus and
    planned load, what they swam, and their meets."""
    sw = me.swimmer
    p = season_planner.load(db, sw.squad or "") if sw.squad else None
    pid = None
    if p:
        pid = next((sid for sid, aid in season_planner.app_ids(db, p).items() if aid == sw.id), None)
    if not p or not pid:
        return {"available": False}
    line = p.timeline(f"sw:{pid}")
    today = date.today()
    season_start = date.fromisoformat(line[0]["week_start"])
    weeks_so_far = max(1, min(52, (min(today, date.fromisoformat(line[-1]["week_end"])) - season_start).days // 7 + 2))
    swum = defaultdict(lambda: {"metres": 0, "sessions": 0})
    for w in weekly_load(db, sw.id, weeks_so_far, today=min(today, date.fromisoformat(line[-1]["week_end"])))["weeks"]:
        for r in w["session_list"]:
            swum[r["date"]]["metres"] += r["metres"] or 0
            swum[r["date"]]["sessions"] += 1
    weeks = []
    for w in line:
        a, b = w["week_start"], w["week_end"]
        days = [d for d in swum if a <= d <= b]
        weeks.append({
            "i": w["i"], "week_start": a, "week_end": b, "block": w["phase"], "focus": w["objective"],
            # The planner's load: how hard the week should feel (1.0 = a full week), not a distance.
            "code": w["code"], "load": w["load"], "parts": w["comps"],
            "swum_metres": sum(swum[d]["metres"] for d in days) if a <= str(today) else None,
            "swum_sessions": sum(swum[d]["sessions"] for d in days) if a <= str(today) else None,
            "away": bool(w["away"]), "camp": bool(w["camp"]),
        })
    meets = _season_meets(db, sw.id, season_start, max(date.fromisoformat(line[-1]["week_end"]), today + timedelta(days=365)), today)
    return {"available": True, "squad": sw.squad, "weeks": weeks, "meets": meets,
            "this_week": next((w["i"] for w in line if w["week_start"] <= str(today) <= w["week_end"]), None)}


FUTURE_AFTER_DAYS = 91     # "Future" means three months away or more


def _season_meets(db: DBSession, swimmer_id: int, first: date, last: date, today: date) -> list:
    """Every meet in the season they could go to, not just theirs: whether they're
    entered, whether they swam it, and whether it's been, coming up, or further off.
    Para meets show only to para swimmers (or anyone already down for one)."""
    entered = {m["id"]: m["entries"] for m in _meet_entries(db, swimmer_id, first, last)}
    swam = {mid for (mid,) in db.query(models.SwimTime.meet_id).filter(
        models.SwimTime.swimmer_id == swimmer_id, models.SwimTime.meet_id.isnot(None)).distinct()}
    out = []
    para = bool((db.get(models.Swimmer, swimmer_id).para_class or "").strip())
    for m in db.query(models.Meet).filter(models.Meet.date >= first, models.Meet.date <= last).order_by(models.Meet.date):
        # a para meet isn't one a swimmer without a para class can go to
        if m.entry_rule == "para" and not para and m.id not in entered and m.id not in swam:
            continue
        end = m.date_to or m.date
        when = "past" if end < today else "future" if (m.date - today).days >= FUTURE_AFTER_DAYS else "soon"
        out.append({"id": m.id, "name": m.name, "date": str(m.date), "date_to": str(m.date_to) if m.date_to else None,
                    "location": m.location, "course": m.course, "when": when,
                    "entered": m.id in entered, "swam": m.id in swam, "entries": entered.get(m.id, [])})
    return out


# ---------------------------------------------------------------- goals

def _coach_goal(t: models.SwimmerTarget) -> dict:
    return {"id": t.id, "label": t.label, "event": t.event, "course": t.course,
            "target_time_seconds": t.target_time_seconds, "deadline": str(t.deadline) if t.deadline else None,
            "meet": t.meet.name if t.meet else None, "achieved": bool(t.achieved), "kind": goal_kind(t)}


def own_goal_out(g: models.SwimmerOwnGoal, updates: list, include_held: bool, logs: Optional[list] = None,
                 suggested_by: Optional[str] = None) -> dict:
    return {
        "id": g.id, "label": g.label, "detail": g.detail, "by_when": g.by_when, "status": g.status,
        "kind": g.kind or "training", "meet_id": g.meet_id, "suggested_by": suggested_by,
        "target": g.target, "progress": swimmer_land.goal_progress(g.target, logs or []),
        "held": g.held, "created_at": g.created_at.isoformat() if g.created_at else None,
        "updates": [
            {"id": u.id, "rating": u.rating, "text": u.text, "held": u.held,
             "created_at": u.created_at.isoformat() if u.created_at else None}
            for u in sorted(updates, key=lambda u: (u.created_at or datetime.min.replace(tzinfo=timezone.utc), u.id), reverse=True)
            if include_held or not u.held
        ],
    }


def own_goals(db: DBSession, swimmer_id: int, include_held: bool, logs: Optional[list] = None) -> list:
    """``logs``: the land training the reader may see, for goals tied to an exercise. The
    coach's is what was shared with them."""
    goals = db.query(models.SwimmerOwnGoal).filter(models.SwimmerOwnGoal.swimmer_id == swimmer_id).order_by(
        models.SwimmerOwnGoal.id).all()
    if not include_held:
        goals = [g for g in goals if not g.held]
    ups = defaultdict(list)
    if goals:
        for u in db.query(models.SwimmerGoalUpdate).filter(
                models.SwimmerGoalUpdate.goal_id.in_([g.id for g in goals])):
            ups[u.goal_id].append(u)
    if logs is None:
        logs = swimmer_land.coach_logs(db, swimmer_id) if any(g.target for g in goals) else []
    by = {g.suggested_by for g in goals if g.suggested_by}
    names = {c.id: c.name for c in db.query(models.LandCoach).filter(models.LandCoach.id.in_(by))} if by else {}
    return [own_goal_out(g, ups[g.id], include_held, logs, names.get(g.suggested_by)) for g in goals]


@router.get("/goals")
def goals(me: Me = Depends(ready), db: DBSession = Depends(get_db)):
    coach = db.query(models.SwimmerTarget).filter(models.SwimmerTarget.swimmer_id == me.swimmer.id).order_by(
        models.SwimmerTarget.achieved, models.SwimmerTarget.deadline, models.SwimmerTarget.id).all()
    return {"coach_goals": [_coach_goal(t) for t in coach], "own_goals": own_goals(
        db, me.swimmer.id, not me.preview, None if me.preview else swimmer_land.own_logs(db, me.swimmer.id))}


class NewGoal(BaseModel):
    label: Optional[str] = None
    detail: Optional[str] = None
    by_when: Optional[str] = None
    kind: str = "training"              # training / racing / meet / land
    meet_id: Optional[int] = None       # for a meet: the gala they're aiming at
    target: Optional[dict] = None       # for land: an exercise and the number they're after


def _clean(text: Optional[str], limit: int) -> Optional[str]:
    text = " ".join(str(text or "").split())
    if len(text) > limit:
        raise HTTPException(422, f"Keep it to {limit} characters.")
    return text or None


@router.post("/goals")
def add_goal(body: NewGoal, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    kind = body.kind if body.kind in ("training", "racing", "meet", "land") else "training"
    target = swimmer_land.parse_target(body.target) if kind == "land" else None
    meet = None
    if kind == "meet":
        meet = db.get(models.Meet, body.meet_id or 0)
        if not meet:
            raise HTTPException(422, "Pick the gala you're aiming at.")
        taken = db.query(models.SwimmerOwnGoal).filter(
            models.SwimmerOwnGoal.swimmer_id == me.swimmer.id, models.SwimmerOwnGoal.kind == "meet",
            models.SwimmerOwnGoal.meet_id == meet.id, models.SwimmerOwnGoal.status == "active").first()
        if taken:
            return {"goal": own_goal_out(taken, [], True), "held_because": []}
    label = _clean(body.label, side.LABEL_LIMIT) or (meet.name if meet else None)
    if not label:
        raise HTTPException(422, "Write the goal first.")
    detail, by_when = _clean(body.detail, side.TEXT_LIMIT), _clean(body.by_when, 40)
    reasons = side.hold_if_needed(db, " · ".join(
        x for x in (label, detail, by_when, target and target["name"]) if x), "goal", me.swimmer.id, me.access.id)
    g = models.SwimmerOwnGoal(swimmer_id=me.swimmer.id, label=label, detail=detail, by_when=by_when, held=bool(reasons),
                              kind=kind, meet_id=meet.id if meet else None, target=target)
    db.add(g)
    if kind == "land":
        swimmer_land.sync_plan(db, me.swimmer)
    db.commit()
    return {"goal": own_goal_out(g, [], True, swimmer_land.own_logs(db, me.swimmer.id) if target else None), "held_because": reasons}


class GoalChange(BaseModel):
    status: str


@router.patch("/goals/{goal_id}")
def change_goal(goal_id: int, body: GoalChange, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    g = db.get(models.SwimmerOwnGoal, goal_id)
    if not g or g.swimmer_id != me.swimmer.id:
        raise HTTPException(404, "Goal not found")
    if body.status not in {"active", "achieved", "dropped"}:
        raise HTTPException(422, "Unknown status")
    g.status = body.status
    g.closed_at = None if body.status == "active" else datetime.now(timezone.utc)
    if g.kind == "land":
        swimmer_land.sync_plan(db, me.swimmer)
    db.commit()
    return {"ok": True}


class NewUpdate(BaseModel):
    rating: int
    text: Optional[str] = None


@router.post("/goals/{goal_id}/updates")
def add_update(goal_id: int, body: NewUpdate, me: Me = Depends(writer), db: DBSession = Depends(get_db)):
    g = db.get(models.SwimmerOwnGoal, goal_id)
    if not g or g.swimmer_id != me.swimmer.id:
        raise HTTPException(404, "Goal not found")
    if body.rating not in range(1, 6):
        raise HTTPException(422, "Rate it 1 to 5.")
    text = _clean(body.text, side.TEXT_LIMIT)
    reasons = side.hold_if_needed(db, text, "goal_update", me.swimmer.id, me.access.id) if text else []
    u = models.SwimmerGoalUpdate(goal_id=g.id, rating=body.rating, text=text, held=bool(reasons))
    db.add(u)
    db.commit()
    return {"update": {"id": u.id, "rating": u.rating, "text": u.text, "held": u.held,
                       "created_at": u.created_at.isoformat() if u.created_at else None},
            "held_because": reasons}
