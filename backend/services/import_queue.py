"""Maggie's import queue: the coach's old session files into the app (step 7).

1. scan()     - every session file in the chosen folders becomes a queue item
                (one per distinct file content; originals are only read).
2. process()  - Maggie reads an item (code for the Excel template, the AI for
                the rest). Her reading is kept on the item, so a file is never
                paid for twice. A clean reading becomes a session at once; an
                uncertain one waits for the coach.
3. The coach approves, skips or opens a waiting item, and answers Maggie's
   questions about shorthand. An answer goes into the glossary, and the items
   that used that term are read again.

Imported sessions are marked source="history"; who they were for comes from
the folder (a camp folder makes a camp session). A session already in the app
for the same date, time of day and squad is never imported twice.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from backend import models
from backend.services import history_import as H
from backend.services import session_builder as SB
from backend.services import session_notation as N
from backend.services import workbooks as W

CLUB = W.CLUB


def glossary_text(db: DBSession) -> str:
    W.ensure_workbooks(db)
    g = W.get_page(db, "records", "glossary.md")
    return W.parse(g.content)[1] if g else ""


def scan(db: DBSession, roots) -> dict:
    files, skipped = H.find_files(roots)
    known = {sha for (sha,) in db.query(models.ImportItem.sha1).filter(models.ImportItem.club == CLUB)}
    added = 0
    for f in files:
        sha = H.fingerprint(f)
        if sha in known:
            continue
        known.add(sha)
        db.add(models.ImportItem(club=CLUB, path=str(f.path), sha1=sha, period=f.period, camp=f.camp, squad=f.squad,
                                 file_date=f.date, slot=f.slot, week_code=f.week_code, status="new"))
        added += 1
    db.commit()
    return {"found": len(files), "added": added, "skipped": dict(skipped)}


UPLOAD_TYPES = {".pdf", ".docx", ".txt", ".rtf", ".xlsx"}


def _words(name: str, data: bytes) -> str:
    ext = Path(name).suffix.lower()
    if ext == ".pdf":
        return H.pdf_text(data)
    if ext == ".docx":
        return H.docx_text(data)
    if ext == ".rtf":
        return H.rtf_text(data)
    if ext == ".xlsx":
        return H.xlsx_text(H.read_cells(data))
    return data.decode("utf-8-sig", errors="ignore")


def upload(db: DBSession, files: list, camp: Optional[str] = None, squad: Optional[str] = None,
           today: Optional[date] = None) -> dict:
    """Session files sent from the coach's phone or computer, as [(name, bytes)].

    The sheets of one session - one per group or lane, as the Session Builder
    prints them - go in together as one item, so Maggie reads the whole session
    with its groups. Which session a sheet belongs to comes from the sheet's own
    heading (day, AM/PM, times), else its file name."""
    sessions: dict = {}
    unread = []
    for name, data in files:
        name = Path(name or "file").name
        if Path(name).suffix.lower() not in UPLOAD_TYPES:
            unread.append(f"{name}: not a file Maggie can read")
            continue
        try:
            text = _words(name, data).strip()
        except Exception:  # noqa: BLE001 - one bad file never stops the rest
            text = ""
        if not text:
            unread.append(f"{name}: no words in it")
            continue
        head = H.sheet_header(text, name, today)
        day = head["date"] or H.guess_date(Path(name).stem, None)
        slot = head["slot"]
        if not slot:
            m = re.search(r"\b(AM|PM)\b", Path(name).stem.replace("-", " "), re.I)
            slot = m.group(1).upper() if m else None
        if not day:
            unread.append(f"{name}: no date on the sheet or in its name")
            continue
        entry = sessions.setdefault((day, slot), {"sheets": [], "head": head})
        if text not in [t for _, t, _ in entry["sheets"]]:          # the same sheet twice counts once
            entry["sheets"].append((name, text, head))
    known = {sha for (sha,) in db.query(models.ImportItem.sha1).filter(models.ImportItem.club == CLUB)}
    added, already = 0, 0
    for (day, slot), entry in sorted(sessions.items(), key=lambda kv: (kv[0][0], kv[0][1] or "")):
        sheets = sorted(entry["sheets"], key=lambda x: x[0])
        combined = "\n\n".join(f"=== SHEET {i + 1} of {len(sheets)}: {h['group'] or name} ===\n{t}"
                                for i, (name, t, h) in enumerate(sheets))
        sha = hashlib.sha1(combined.encode("utf-8")).hexdigest()
        if sha in known:
            already += 1
            continue
        known.add(sha)
        head = entry["head"]
        label = sheets[0][0] + (f" (+{len(sheets) - 1} more sheets)" if len(sheets) > 1 else "")
        db.add(models.ImportItem(
            club=CLUB, path=f"uploaded/{label}", sha1=sha, period=H.season_of_date(day),
            camp=(camp or "").strip() or None, squad=(squad or "").strip() or head.get("squad"), file_date=day, slot=slot,
            status="new", text=combined,
            meta={"files": [n for n, _, _ in sheets], "start": head["start"], "end": head["end"],
                  "venue": head["venue"], "groups": [h["group"] for _, _, h in sheets if h["group"]]}))
        added += 1
    db.commit()
    return {"sessions": added, "already": already, "unread": unread}


def _info(item: models.ImportItem) -> H.FileInfo:
    p = Path(item.path)
    return H.FileInfo(path=p, period=item.period or "unknown", squad=item.squad, camp=item.camp, week_code=item.week_code,
                      ext=p.suffix.lower(), sha1=item.sha1, date=item.file_date, slot=item.slot)


def _existing_session(db: DBSession, d: Optional[date], slot: Optional[str], squad: Optional[str], camp: Optional[str]):
    """A session already in the app for the same day, time of day, squad and camp-or-home."""
    if not d:
        return None
    for s in db.query(models.Session).filter(models.Session.date == d).all():
        s_slot = (s.builder or {}).get("slot") or (SB.slot_of(s.start_time) if s.start_time else None)
        if s_slot and slot and s_slot != slot:
            continue
        if bool(camp) != ((s.audience or {}).get("kind") == "camp"):
            continue
        if squad and s.squad and s.squad != squad:
            continue
        if s.builder or s.groups:
            return s
    return None


def process(db: DBSession, item: models.ImportItem, use_ai: bool = True) -> str:
    """Read one queued file and either import it or leave it for the coach."""
    info = _info(item)
    meta = item.meta or {}
    if item.text is None and not info.path.exists():
        item.status, item.error = "failed", "The file is no longer there (it may be online only in Dropbox)."
        db.commit()
        return item.status
    sheets = len(meta.get("files") or []) or 1
    r = H.read_file(info, glossary=glossary_text(db), use_ai=use_ai, text=item.text,
                    formats=H.SHEETS_LAYOUT.format(n=sheets) if item.text and sheets > 1 else "",
                    max_tokens=min(4000 + 1500 * (sheets - 1), 12000))
    if r.session and meta:
        # The sheet says when it ran; the reading never needs to guess.
        r.session["start"] = r.session.get("start") or meta.get("start") or ""
        r.session["end"] = r.session.get("end") or meta.get("end") or ""
        r.session["venue"] = r.session.get("venue") or meta.get("venue") or ""
    item.method, item.error = r.method, r.error or None
    if r.status == "skipped":
        db.commit()
        return item.status                              # left as new until the AI may be used
    if r.status == "failed":
        item.status = "failed"
        db.commit()
        return item.status
    item.draft = r.session
    item.totals, item.notes, item.flagged, item.terms = r.totals, r.notes, r.flagged, r.unknown_terms
    if r.status == "clean":
        import_item(db, item)
    else:
        item.status = "pending"
        db.commit()
    return item.status


def import_item(db: DBSession, item: models.ImportItem, draft: Optional[dict] = None) -> Optional[models.Session]:
    """Make the session from an item's reading (once)."""
    if item.session_id:
        return db.get(models.Session, item.session_id)
    b = json.loads(json.dumps(draft or item.draft or {}))
    try:
        d = date.fromisoformat(b.get("date") or "") if b.get("date") else item.file_date
    except ValueError:
        d = item.file_date
    if not d:
        item.status, item.error = "pending", "No date for this session; add one before importing."
        db.commit()
        return None
    slot = b.get("slot") or item.slot or "AM"
    dup = _existing_session(db, d, slot, item.squad, item.camp)
    if dup:
        item.status, item.session_id = "duplicate", dup.id
        db.commit()
        return dup
    b["date"], b["slot"] = d.isoformat(), slot
    squad = item.squad or ("Leeds" if "leeds" in item.path.lower() else None)
    s = models.Session(date=d, squad=squad, status="completed", source="history",
                       start_time=b.get("start") or None, end_time=b.get("end") or None,
                       audience={"kind": "camp", "label": item.camp} if item.camp else None)
    db.add(s)
    db.flush()
    SB.apply_builder(db, s, b)
    item.session_id, item.status = s.id, "imported"
    db.commit()
    return s


def skip(db: DBSession, item: models.ImportItem) -> None:
    item.status = "skipped"
    db.commit()


def questions(db: DBSession, limit: int = 30) -> list:
    """Shorthand Maggie wasn't sure of, most used first, with an example of each."""
    count, example = Counter(), {}
    for it in db.query(models.ImportItem).filter(models.ImportItem.club == CLUB, models.ImportItem.status == "pending").all():
        for t in {str(x).strip() for x in it.terms or [] if str(x).strip()}:
            count[t] += 1
            example.setdefault(t, Path(it.path).name)
    return [{"term": t, "files": n, "example": example[t]} for t, n in count.most_common(limit)]


def answer(db: DBSession, term: str, meaning: str) -> dict:
    """The coach's answer goes into the glossary, and the files that used the term are read again."""
    term, meaning = term.strip(), meaning.strip()
    if not term or not meaning:
        raise W.WorkbookError("Give the term and what it means.")
    W.ensure_workbooks(db)
    page = W.get_page(db, "records", "glossary.md")
    current = W.read_section(page.content, "Shorthand") or ""
    body = "\n".join(x for x in current.splitlines()[1:] if x.strip())
    W.write_section(db, "records", "glossary.md", "Shorthand", (body + f"\n- **{term}**: {meaning}").strip(), author=W.COACH,
                    reason=f"answered Maggie's question about {term}", trigger=f"glossary:{term}")
    again = 0
    for it in db.query(models.ImportItem).filter(models.ImportItem.club == CLUB, models.ImportItem.status == "pending").all():
        if term in {str(x).strip() for x in it.terms or []}:
            it.status = "new"
            again += 1
    db.commit()
    return {"term": term, "to_read_again": again}


def overview(db: DBSession) -> dict:
    by = defaultdict(Counter)
    for it in db.query(models.ImportItem.period, models.ImportItem.status).filter(models.ImportItem.club == CLUB).all():
        by[it.period or "unknown"][it.status] += 1
    return {"periods": {k: dict(v) for k, v in sorted(by.items())}}


def item_out(it: models.ImportItem) -> dict:
    preview = ""
    if it.draft:
        b = N.normalize_session(json.loads(json.dumps(it.draft)))
        preview = N.session_text(b, b.get("effSys") or N.DEFAULT_SYS)
    return {"id": it.id, "file": Path(it.path).name, "folder": str(Path(it.path).parent), "period": it.period, "camp": it.camp,
            "date": it.file_date.isoformat() if it.file_date else None, "slot": it.slot, "status": it.status,
            "method": it.method, "totals": it.totals or [], "notes": it.notes or [], "flagged": it.flagged or [],
            "terms": it.terms or [], "error": it.error, "session_id": it.session_id, "preview": preview}


def run_batch(db: DBSession, limit: int = 50, use_ai: bool = True) -> dict:
    """Read the next queued files (oldest seasons last, so this season's are first)."""
    items = db.query(models.ImportItem).filter(models.ImportItem.club == CLUB, models.ImportItem.status == "new") \
        .order_by(models.ImportItem.period.desc(), models.ImportItem.file_date.desc()).limit(limit).all()
    done = Counter(process(db, it, use_ai=use_ai) for it in items)
    return {"read": len(items), **dict(done)}
