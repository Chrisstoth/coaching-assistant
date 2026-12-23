"""Who can enter a meet.

Most meets are open to the squad. Some aren't: a meet with qualifying times
takes only swimmers who have made one, a para meet only para swimmers, and
some meets take only the swimmers the coach picks. The coach says which on the
meet; this works out, swimmer by swimmer, whether each one can go and why, so
the add-swimmer list, the meet page and the staff all read the same answer.

The answer is a hint, never a lock: the coach can still add anyone (a para
class not yet recorded, a time swum at a meet not yet imported).
"""
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models

RULES = {
    "open": "Open to everyone",
    "qualifying": "Qualifying times needed",
    "para": "Para swimmers only",
    "selected": "Selected swimmers only",
}


def clean_rule(value) -> Optional[str]:
    """A rule from the client: one of RULES, with open stored as None."""
    v = (value or "").strip().lower()
    if v in ("", "open"):
        return None
    if v not in RULES:
        raise ValueError("Entry is open, qualifying, para or selected")
    return v


def rule_label(meet: models.Meet) -> str:
    return RULES.get(meet.entry_rule or "open", RULES["open"])


def _qualifying_status(meet: models.Meet, swimmer_ids: list, db: DBSession) -> tuple[bool, dict]:
    """Whether the meet has standards loaded (not archived), and each swimmer's best standing
    against them: qualified / consideration / chasing / not_qualified."""
    set_ids = [s.id for s in db.query(models.QualificationStandardSet).filter(
        models.QualificationStandardSet.meet_id == meet.id,
        models.QualificationStandardSet.status != "archived",
    )]
    if not set_ids:
        return False, {}
    rows = (db.query(models.QualificationAssessment, models.QualificationStandard)
            .join(models.QualificationStandard, models.QualificationAssessment.standard_id == models.QualificationStandard.id)
            .filter(models.QualificationAssessment.standard_set_id.in_(set_ids),
                    models.QualificationAssessment.swimmer_id.in_(swimmer_ids))
            .all())
    rank = {"qualified": 3, "consideration": 2, "chasing": 1, "not_qualified": 0}
    out = {sid: "not_qualified" for sid in swimmer_ids}
    events = {sid: [] for sid in swimmer_ids}
    for a, std in rows:
        if a.status == "achieved" and std.standard_type in {"automatic", "qualifying"}:
            got = "qualified"
            events[a.swimmer_id].append(std.canonical_event)
        elif a.status == "achieved":
            got = "consideration"
        elif a.status in {"chasing", "conversion_required"}:
            got = "chasing"
        else:
            got = "not_qualified"
        if rank[got] > rank[out[a.swimmer_id]]:
            out[a.swimmer_id] = got
    return True, {sid: (out[sid], sorted(set(events[sid]))) for sid in swimmer_ids}


def check(meet: models.Meet, swimmers: list, db: DBSession) -> dict:
    """{swimmer_id: {"ok": True | False | None, "reason": str}} for each swimmer.
    ok None means the app can't tell: the coach decides."""
    rule = meet.entry_rule or "open"
    out = {}
    if rule == "open":
        return {s.id: {"ok": True, "reason": ""} for s in swimmers}
    if rule == "para":
        for s in swimmers:
            cls = (s.para_class or "").strip()
            out[s.id] = {"ok": True, "reason": cls} if cls else {"ok": False, "reason": "No para class recorded"}
        return out
    if rule == "selected":
        return {s.id: {"ok": None, "reason": "Selected swimmers only"} for s in swimmers}
    # qualifying
    has_standards, status = _qualifying_status(meet, [s.id for s in swimmers], db)
    for s in swimmers:
        if not has_standards:
            out[s.id] = {"ok": None, "reason": "Add the qualifying times to check"}
            continue
        st, events = status[s.id]
        if st == "qualified":
            shown = ", ".join(events[:3]) + (f" +{len(events) - 3}" if len(events) > 3 else "")
            out[s.id] = {"ok": True, "reason": f"Qualified: {shown}" if shown else "Qualified"}
        elif st == "consideration":
            out[s.id] = {"ok": None, "reason": "Consideration time only"}
        elif st == "chasing":
            out[s.id] = {"ok": False, "reason": "Close to a qualifying time"}
        else:
            out[s.id] = {"ok": False, "reason": "No qualifying time yet"}
    return out
