"""Pairing Club Organiser's weekly slots with the pool slots in our timetable.

Club Organiser's "session" is a weekly slot (5805 is every Thursday 05:30); the
date goes with it. A register here belongs to a pool slot, so each pool slot that
is registered needs the Club Organiser slot number that means the same session.

A suggestion is an exact weekday and start time. The coach confirms before
anything is saved, as with the swimmer pairing.
"""

from __future__ import annotations

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services.club_organiser_links import LinkError

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def pool_label(slot) -> str:
    base = f"{DAYS[slot.day_of_week]} {slot.time}"
    return f"{base} · {slot.label}" if slot.label and slot.label != f"{DAYS[slot.day_of_week]} {slot.time}" else base


def _pool_row(slot) -> dict:
    return {"pool_slot_id": slot.id, "pool_label": pool_label(slot)}


def current_slots(db: DBSession, on_site: set | None = None) -> list[dict]:
    rows = db.query(models.ClubOrganiserSlot).all()
    out = [
        {
            "pool_slot_id": r.pool_slot_id,
            "pool_label": pool_label(r.pool_slot) if r.pool_slot else None,
            "co_slot_id": r.co_slot_id,
            "co_label": r.co_label,
            "on_site": None if on_site is None else r.co_slot_id in on_site,
        }
        for r in rows
    ]
    return sorted(out, key=lambda x: (x["pool_label"] or ""))


def suggest(db: DBSession, co_slots: list[dict]) -> dict:
    """Current pairs, suggested ones (same weekday and start time), and what is left on each side."""
    on_site = {s["co_slot_id"] for s in co_slots}
    pairs = db.query(models.ClubOrganiserSlot).all()
    taken_pool = {p.pool_slot_id for p in pairs}
    taken_co = {p.co_slot_id for p in pairs}
    pool = (
        db.query(models.PoolSlot).filter(models.PoolSlot.active.is_(True))
        .order_by(models.PoolSlot.day_of_week, models.PoolSlot.time).all()
    )
    free_pool = [p for p in pool if p.id not in taken_pool]
    free_co = [c for c in co_slots if c["co_slot_id"] not in taken_co]

    suggestions, used_pool, used_co = [], set(), set()
    for c in free_co:
        same = [p for p in free_pool if p.day_of_week == c["weekday"] and p.time == c["time"]]
        others = [x for x in free_co if x["weekday"] == c["weekday"] and x["time"] == c["time"]]
        # exactly one on each side, or it is a choice for the coach
        if len(same) == 1 and len(others) == 1 and same[0].id not in used_pool:
            used_pool.add(same[0].id)
            used_co.add(c["co_slot_id"])
            suggestions.append({**_pool_row(same[0]), "co_slot_id": c["co_slot_id"], "co_label": c["label"]})
    return {
        "slots": current_slots(db, on_site),
        "suggestions": suggestions,
        "unmatched": [{"co_slot_id": c["co_slot_id"], "co_label": c["label"]} for c in free_co if c["co_slot_id"] not in used_co],
        "free_pool_slots": [_pool_row(p) for p in free_pool if p.id not in used_pool],
    }


def save_slots(db: DBSession, pairs: list[dict]) -> int:
    seen_pool: set[int] = set()
    seen_co: set[str] = set()
    saved = 0
    for pair in pairs:
        pool_slot_id = pair.get("pool_slot_id")
        number = str(pair.get("co_slot_id") or "").strip()
        if not number.isdigit():
            raise LinkError("That is not a Club Organiser slot number.")
        if pool_slot_id in seen_pool or number in seen_co:
            raise LinkError("A pool slot, or a Club Organiser slot, was chosen twice.")
        slot = db.query(models.PoolSlot).filter(models.PoolSlot.id == pool_slot_id).first()
        if not slot:
            raise LinkError("Pool slot not found.")
        seen_pool.add(pool_slot_id)
        seen_co.add(number)
        db.query(models.ClubOrganiserSlot).filter(
            (models.ClubOrganiserSlot.pool_slot_id == slot.id) | (models.ClubOrganiserSlot.co_slot_id == number)
        ).delete(synchronize_session=False)
        label = " ".join(str(pair.get("co_label") or "").split())[:160] or None
        db.add(models.ClubOrganiserSlot(pool_slot_id=slot.id, co_slot_id=number, co_label=label))
        saved += 1
    db.commit()
    return saved


def unlink(db: DBSession, pool_slot_id: int) -> bool:
    count = db.query(models.ClubOrganiserSlot).filter(models.ClubOrganiserSlot.pool_slot_id == pool_slot_id).delete()
    db.commit()
    return bool(count)
