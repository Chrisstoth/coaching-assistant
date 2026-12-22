"""What a swimmer's page leads with, for the coach and for the swimmer alike:
where they are in the season (macro.meso.micro), and the galas coming up with how
much each one matters to them (A / B / C)."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import season_planner

PRIORITY_ORDER = {"A": 0, "B": 1, "C": 2}


def week_key(db: DBSession, swimmer: models.Swimmer, today: Optional[date] = None) -> Optional[dict]:
    """This week on the swimmer's own line of the season plan: its code
    ("2.3.1" = macro 2, meso 3, micro 1), block, focus and planned load."""
    today = today or date.today()
    if not swimmer or not swimmer.squad:
        return None
    try:
        p = season_planner.load(db, swimmer.squad)
        if not p:
            return None
        pid = next((sid for sid, aid in season_planner.app_ids(db, p).items() if aid == swimmer.id), None)
        line = p.timeline(f"sw:{pid}") if pid else None
    except Exception:  # noqa: BLE001 - no plan, or one the planner can't read: the page shows without it
        return None
    if not line:
        return None
    w = next((w for w in line if w["week_start"] <= str(today) <= w["week_end"]), None)
    if not w:
        return None
    parts = str(w.get("code") or "").split(".")
    off = w.get("code") == "Off"
    return {
        "code": w.get("code"),
        "macro": None if off else (parts[0] if len(parts) > 0 else None),
        "meso": None if off or len(parts) < 2 else parts[1],
        "micro": None if off or len(parts) < 3 else parts[2],
        "block": w.get("phase"), "focus": w.get("objective"),
        "load": w.get("load"), "parts": w.get("comps"),
        "week_start": w["week_start"], "week_end": w["week_end"],
        "away": bool(w.get("away")), "camp": bool(w.get("camp")),
    }


def _entries(db: DBSession, swimmer_id: int, meet_ids: list) -> dict:
    out: dict = {}
    if not meet_ids:
        return out
    for e in db.query(models.MeetEntry).filter(models.MeetEntry.swimmer_id == swimmer_id,
                                               models.MeetEntry.meet_id.in_(meet_ids)).all():
        ev = e.meet_event
        ms = ev.meet_session if ev else None
        out.setdefault(e.meet_id, []).append({
            "event": e.event_name, "entry_time": e.entry_time, "priority": e.priority,
            "event_number": ev.event_number if ev else None,
            "session": ms.name if ms else None, "day": str(ms.date) if ms and ms.date else None,
            "warm_up": ms.warm_up_time if ms else None, "start": ms.start_time if ms else None,
        })
    for rows in out.values():
        rows.sort(key=lambda r: (r["day"] or "", r["event_number"] or 0))
    return out


def racing_calendar(db: DBSession, swimmer_id: int, today: Optional[date] = None, months: int = 6,
                    own_targets: Optional[set] = None, own_plans: Optional[dict] = None) -> list:
    """Every gala from today to ``months`` ahead, and how it stands for this swimmer:
    entered (and in what, on which day), targeted by the coach, picked by the swimmer,
    and its priority. The priority is the coach's (A / B / C) on the meet target,
    else the highest on any of their entries. own_plans (the swimmer's side only)
    adds what the swimmer said: going, their own priority and events."""
    today = today or date.today()
    last = today + timedelta(days=int(months * 30.5))
    meets = (db.query(models.Meet)
             .filter(models.Meet.date <= last, (models.Meet.date_to >= today) | (models.Meet.date >= today))
             .order_by(models.Meet.date).all())
    ids = [m.id for m in meets]
    targets = {t.meet_id: t for t in db.query(models.MeetTarget).filter(
        models.MeetTarget.swimmer_id == swimmer_id, models.MeetTarget.meet_id.in_(ids)).all()} if ids else {}
    entries = _entries(db, swimmer_id, ids)
    out = []
    for m in meets:
        t = targets.get(m.id)
        rows = entries.get(m.id, [])
        priority = (t.priority if t and t.priority else None) or min(
            (r["priority"] for r in rows if r["priority"] in PRIORITY_ORDER),
            key=lambda p: PRIORITY_ORDER[p], default=None)
        out.append({
            "id": m.id, "name": m.name, "date": str(m.date), "date_to": str(m.date_to) if m.date_to else None,
            "location": m.location, "course": m.course, "level": m.level,
            "entered": bool(rows), "targeted": bool(t),
            "my_target": bool(own_targets and m.id in own_targets) or bool((own_plans or {}).get(m.id, {}).get("going")),
            "my_plan": (own_plans or {}).get(m.id),
            "priority": (priority or "").upper() or None,
            "target_events": list(t.events or []) if t else [],
            "entries": rows,
            "days_away": (m.date - today).days,
        })
    return out


def next_meet(calendar: list) -> Optional[dict]:
    """The first gala coming up that they're entered in or targeted for."""
    return next((m for m in calendar if m["entered"] or m["targeted"] or m["my_target"]), None)
