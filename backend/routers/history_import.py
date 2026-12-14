"""Maggie's desk: the history import queue, her questions, and the style review."""
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.database import get_db
from backend.services import import_queue as Q
from backend.services import style_review as SR
from backend.services import workbooks as W
from backend.services.ai_operations import enqueue_operation, operation_out

router = APIRouter()


class Roots(BaseModel):
    roots: list[str]


class RunIn(BaseModel):
    limit: int = 50
    use_ai: bool = True


class ItemDecision(BaseModel):
    action: str                  # import / skip
    draft: Optional[dict] = None


class Answer(BaseModel):
    term: str
    meaning: str


class StyleAnswer(BaseModel):
    statement: str
    choice: str                  # moved_on / still_do / sometimes
    reason: Optional[str] = None


def _settings(db: DBSession) -> models.SessionPresentationSettings:
    s = db.query(models.SessionPresentationSettings).first()
    if not s:
        s = models.SessionPresentationSettings(id=1)
        db.add(s)
        db.flush()
    return s


@router.get("")
def overview(db: DBSession = Depends(get_db)):
    return {"roots": _settings(db).import_roots or [], **Q.overview(db), "questions": len(Q.questions(db))}


@router.put("/roots")
def set_roots(body: Roots, db: DBSession = Depends(get_db)):
    s = _settings(db)
    s.import_roots = [r.strip() for r in body.roots if r.strip()]
    db.commit()
    return {"roots": s.import_roots}


@router.post("/scan")
def scan(db: DBSession = Depends(get_db)):
    roots = _settings(db).import_roots or []
    if not roots:
        raise HTTPException(status_code=422, detail="Add the folders your sessions are in first.")
    return Q.scan(db, roots)


MAX_UPLOAD_FILES = 60
MAX_UPLOAD_BYTES = 8 * 1024 * 1024


@router.post("/upload")
async def upload(files: list[UploadFile] = File(...), camp: Optional[str] = Form(None),
                 squad: Optional[str] = Form(None), db: DBSession = Depends(get_db)):
    """Session files from the coach's phone or computer. The sheets of each session go
    in as one, and Maggie starts reading them straight away."""
    if not files:
        raise HTTPException(status_code=422, detail="Choose some session files first.")
    if len(files) > MAX_UPLOAD_FILES:
        raise HTTPException(status_code=422, detail=f"Up to {MAX_UPLOAD_FILES} files at a time.")
    got = []
    for f in files:
        data = await f.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"{f.filename} is too big (8 MB at most).")
        got.append((f.filename or "file", data))
    out = Q.upload(db, got, camp=camp, squad=squad)
    if out["sessions"]:
        enqueue_operation(db, operation_type="history_import_batch",
                          title=f"Maggie reads {out['sessions']} uploaded sessions",
                          payload={"limit": max(out["sessions"], 1), "use_ai": True})
        db.commit()
    return out


@router.post("/run", status_code=202)
def run(body: RunIn, db: DBSession = Depends(get_db)):
    """Maggie reads the next files in the background; the page shows progress from the counts."""
    op = enqueue_operation(db, operation_type="history_import_batch", title=f"Maggie reads {body.limit} old sessions",
                           payload={"limit": max(1, min(body.limit, 200)), "use_ai": body.use_ai})
    db.commit()
    return operation_out(op)


@router.get("/items")
def items(status: str = "pending", limit: int = 30, offset: int = 0, db: DBSession = Depends(get_db)):
    rows = db.query(models.ImportItem).filter(models.ImportItem.club == Q.CLUB, models.ImportItem.status == status) \
        .order_by(models.ImportItem.file_date.desc()).offset(offset).limit(limit).all()
    return [Q.item_out(r) for r in rows]


@router.post("/items/{item_id}")
def decide(item_id: int, body: ItemDecision, db: DBSession = Depends(get_db)):
    it = db.get(models.ImportItem, item_id)
    if not it:
        raise HTTPException(status_code=404, detail="No such file")
    if body.action == "skip":
        Q.skip(db, it)
    elif body.action == "import":
        s = Q.import_item(db, it, body.draft)
        if not s:
            raise HTTPException(status_code=422, detail=it.error or "Could not import it")
    else:
        raise HTTPException(status_code=422, detail="Import or skip")
    return Q.item_out(it)


@router.get("/questions")
def questions(db: DBSession = Depends(get_db)):
    return Q.questions(db)


@router.post("/questions")
def answer(body: Answer, db: DBSession = Depends(get_db)):
    try:
        return Q.answer(db, body.term, body.meaning)
    except W.WorkbookError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.get("/style")
def style_stats(db: DBSession = Depends(get_db)):
    return SR.period_stats(db)


@router.post("/style/candidates")
def style_candidates(db: DBSession = Depends(get_db)):
    return {"statements": SR.candidates(db)}


@router.post("/style/answer")
def style_answer(body: StyleAnswer, db: DBSession = Depends(get_db)):
    try:
        return SR.answer(db, body.statement, body.choice, body.reason)
    except W.WorkbookError as e:
        raise HTTPException(status_code=422, detail=str(e))
