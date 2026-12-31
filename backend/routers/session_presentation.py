import json
import re

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.database import get_db
from backend.services import level_names
from backend.services.claude_service import FAST_MODEL, create_message, response_text
from backend.services.terminology import CANONICAL_ZONES, DEFAULT_LEVELS


router = APIRouter()

def _default_payload() -> dict:
    return {
        "club_name": "",
        "logo_data_url": None,
        "club_colour": None,
        "terminology_name": "LaneWatch energy zones",
        "terminology_levels": DEFAULT_LEVELS,
    }


def _settings_out(row: models.SessionPresentationSettings | None) -> dict:
    if not row:
        return _default_payload()
    return {
        "club_name": row.club_name or "",
        "logo_data_url": row.logo_data_url,
        "club_colour": row.club_colour,
        "terminology_name": row.terminology_name or "Custom system",
        "terminology_levels": row.terminology_levels or [],
        "updated_at": row.updated_at,
    }


def clean_club_colour(value) -> str | None:
    """The club's one colour as "#rrggbb", or None for LaneWatch blue."""
    if value in (None, ""):
        return None
    raw = str(value).strip().lstrip("#").lower()
    if re.fullmatch(r"[0-9a-f]{3}", raw):
        raw = "".join(c * 2 for c in raw)
    if not re.fullmatch(r"[0-9a-f]{6}", raw):
        raise HTTPException(status_code=422, detail="Club colour must be a colour like #c8102e")
    return "#" + raw


def _clean_levels(value) -> list[dict]:
    if not isinstance(value, list) or len(value) > 20:
        raise HTTPException(status_code=422, detail="Terminology levels must be a list of at most 20 items")
    cleaned = []
    seen_ids = set()
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail="Each terminology level must be an object")
        label = str(item.get("label") or "").strip()[:60]
        if not label:
            raise HTTPException(status_code=422, detail="Every terminology level needs a label")
        raw_id = str(item.get("id") or label).strip().lower()
        level_id = re.sub(r"[^a-z0-9_-]+", "-", raw_id).strip("-")[:60] or f"level-{index + 1}"
        if level_id in seen_ids:
            level_id = f"{level_id}-{index + 1}"
        seen_ids.add(level_id)
        canonical = str(item.get("canonical_zone") or "").strip().lower()
        if canonical not in CANONICAL_ZONES:
            canonical = "mixed"
        colour = str(item.get("colour") or "#2563eb").strip()
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
            colour = "#2563eb"
        cleaned.append({
            "id": level_id,
            "label": label,
            "description": str(item.get("description") or "").strip()[:500],
            "colour": colour.lower(),
            "canonical_zone": canonical,
        })
    return cleaned


def _with_names(db: DBSession, out: dict) -> dict:
    names, from_hub = level_names.current(db)
    return {**out, "level_names": names, "level_names_from_hub": from_hub}


@router.get("")
def get_settings(db: DBSession = Depends(get_db)):
    return _with_names(db, _settings_out(db.query(models.SessionPresentationSettings).first()))


@router.put("/level-names")
def update_level_names(body: dict = Body(...), db: DBSession = Depends(get_db)):
    """What the coach calls squads, groups and sub groups. Refused when the club hub sets them."""
    try:
        level_names.save(db, body)
    except level_names.NamesError as exc:
        names, from_hub = level_names.current(db)
        raise HTTPException(status_code=409 if from_hub else 422, detail=str(exc)) from exc
    return _with_names(db, _settings_out(db.query(models.SessionPresentationSettings).first()))


@router.put("")
def update_settings(body: dict = Body(...), db: DBSession = Depends(get_db)):
    """Save what was sent and leave the rest alone.

    The club page sends the club's name, logo and colour; the coach's intensity
    page sends the zone names. Neither may wipe the other's fields."""
    club_name = str(body.get("club_name") or "").strip()[:100]
    terminology_name = str(body.get("terminology_name") or "Custom system").strip()[:100]
    levels = _clean_levels(body.get("terminology_levels") or []) if "terminology_levels" in body else None
    logo = body.get("logo_data_url")
    if logo:
        if not isinstance(logo, str) or not re.match(r"^data:image/(png|jpeg|webp);base64,", logo, re.I):
            raise HTTPException(status_code=422, detail="Logo must be a PNG, JPEG or WebP image")
        if len(logo) > 1_500_000:
            raise HTTPException(status_code=413, detail="Logo is too large; use an image under 1 MB")
    colour = clean_club_colour(body.get("club_colour")) if "club_colour" in body else None

    row = db.query(models.SessionPresentationSettings).first()
    if not row:
        row = models.SessionPresentationSettings(id=1, terminology_name="LaneWatch energy zones",
                                                 terminology_levels=DEFAULT_LEVELS)
        db.add(row)
    if "club_name" in body:
        row.club_name = club_name or None
    if "logo_data_url" in body:
        row.logo_data_url = logo or None
    if "club_colour" in body:
        row.club_colour = colour
    if "terminology_name" in body:
        row.terminology_name = terminology_name
    if levels is not None:
        row.terminology_levels = levels
    db.commit()
    db.refresh(row)
    return _with_names(db, _settings_out(row))


@router.post("/check-equivalencies")
def check_equivalencies(body: dict = Body(...)):
    system_name = str(body.get("terminology_name") or "Custom system").strip()[:100]
    levels = _clean_levels(body.get("terminology_levels") or [])
    if not levels:
        raise HTTPException(status_code=422, detail="Add at least one level before running the AI check")
    source = [{"id": row["id"], "label": row["label"], "description": row["description"]} for row in levels]
    prompt = f"""Map this coach-defined swimming intensity/energy terminology to LaneWatch's stable internal zones.
The coach's definition is authoritative. Use the description and intended training dose, not the label alone.
If a level spans several systems, choose mixed. Kicking is a content category, not an intensity, and should only
be selected when the definition specifically describes kick volume.

SYSTEM NAME: {system_name}
COACH LEVELS: {json.dumps(source, ensure_ascii=False)}
CANONICAL ZONES: {json.dumps(CANONICAL_ZONES)}

Return JSON only as an array with exactly one item per supplied level:
[{{"id":"level-id","canonical_zone":"one exact canonical zone","reason":"one short reason","confidence":"low|moderate|high"}}]"""
    response = create_message(
        model=FAST_MODEL,
        operation="map_energy_terminology",
        max_tokens=min(1800, 160 + len(levels) * 120),
        messages=[{"role": "user", "content": prompt}],
    )
    try:
        raw = response_text(response).strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I | re.S)
        parsed = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=502, detail="The AI check did not return a usable mapping") from exc

    by_id = {str(item.get("id")): item for item in parsed if isinstance(item, dict)} if isinstance(parsed, list) else {}
    mappings = []
    for level in levels:
        suggestion = by_id.get(level["id"], {})
        canonical = str(suggestion.get("canonical_zone") or "mixed").lower()
        if canonical not in CANONICAL_ZONES:
            canonical = "mixed"
        mappings.append({
            "id": level["id"],
            "canonical_zone": canonical,
            "reason": str(suggestion.get("reason") or "No reliable rationale returned.")[:300],
            "confidence": str(suggestion.get("confidence") or "low")[:20],
        })
    return {"mappings": mappings, "model": FAST_MODEL}
