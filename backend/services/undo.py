"""Undo for a ticked card: record every row it touches, then put them back.

While a card runs, every row the database session adds, changes or removes is
written down with what it held before. Undo replays that in reverse: added rows
are removed, changed rows get their old values back, removed rows return.

It is only offered when the record is complete. A bulk statement (an UPDATE or
DELETE that is not row-by-row) cannot be recorded, so a card that used one has
no undo. And it refuses when a row has changed again since, rather than
overwrite the coach's later work.
"""
import base64
from datetime import date, datetime, time
from decimal import Decimal
from typing import Optional

from sqlalchemy import DateTime, event, inspect, select
from sqlalchemy.orm import Session as DBSession

from backend import models


class UndoError(ValueError):
    pass


# ---------------------------------------------------------------------------
# Values to and from JSON
# ---------------------------------------------------------------------------

def _encode(value):
    if isinstance(value, datetime):
        return {"$dt": value.isoformat()}
    if isinstance(value, date):
        return {"$d": value.isoformat()}
    if isinstance(value, time):
        return {"$t": value.isoformat()}
    if isinstance(value, Decimal):
        return {"$n": str(value)}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"$b": base64.b64encode(bytes(value)).decode()}
    return value


def _decode(value):
    if isinstance(value, dict) and len(value) == 1:
        (key, raw), = value.items()
        if key == "$dt":
            return datetime.fromisoformat(raw)
        if key == "$d":
            return date.fromisoformat(raw)
        if key == "$t":
            return time.fromisoformat(raw)
        if key == "$n":
            return Decimal(raw)
        if key == "$b":
            return base64.b64decode(raw)
    return value


def _same(a, b) -> bool:
    if isinstance(a, datetime) and isinstance(b, datetime):
        return a.replace(tzinfo=None) == b.replace(tzinfo=None)
    return a == b


# ---------------------------------------------------------------------------
# Recording
# ---------------------------------------------------------------------------

_ORDER: dict = {}


def _TABLE_ORDER() -> dict:  # noqa: N802 - a cached constant
    if not _ORDER:
        _ORDER.update({t.name: i for i, t in enumerate(models.Base.metadata.sorted_tables)})
    return _ORDER

class Recorder:
    """with Recorder(db) as rec: ... ; rec.log() is the undo record or None."""

    def __init__(self, db: DBSession):
        self.db = db
        self.ops: list = []
        self.complete = True
        self._inserted: set = set()
        self._updated: dict = {}

    def __enter__(self):
        event.listen(self.db, "after_flush", self._after_flush)
        event.listen(self.db, "do_orm_execute", self._on_execute)
        return self

    def __exit__(self, *exc):
        event.remove(self.db, "after_flush", self._after_flush)
        event.remove(self.db, "do_orm_execute", self._on_execute)
        return False

    def _on_execute(self, state):
        if not state.is_select:
            self.complete = False

    @staticmethod
    def _key(obj) -> tuple:
        mapper = inspect(obj).mapper
        pk = mapper.primary_key_from_instance(obj)
        return mapper.local_table.name, tuple(pk)

    @staticmethod
    def _pk_dict(obj) -> dict:
        mapper = inspect(obj).mapper
        values = mapper.primary_key_from_instance(obj)
        return {col.name: _encode(v) for col, v in zip(mapper.local_table.primary_key.columns, values)}

    @staticmethod
    def _rank(obj) -> int:
        """Parents before children, so undo removes children first and
        restores parents first."""
        name = inspect(obj).mapper.local_table.name
        return _TABLE_ORDER().get(name, 0)

    def _after_flush(self, session, flush_context):
        for obj in sorted(session.new, key=self._rank):
            key = self._key(obj)
            if key in self._inserted:
                continue
            self._inserted.add(key)
            self.ops.append({"op": "insert", "table": key[0], "pk": self._pk_dict(obj)})
        for obj in list(session.dirty):
            if not session.is_modified(obj, include_collections=False):
                continue
            key = self._key(obj)
            if key in self._inserted:
                continue
            state = inspect(obj)
            changed_old, changed_new = {}, {}
            for attr in state.mapper.column_attrs:
                history = state.attrs[attr.key].history
                if not history.has_changes():
                    continue
                column = attr.columns[0]
                if column.table is not state.mapper.local_table:
                    continue
                old = history.deleted[0] if history.deleted else None
                new = history.added[0] if history.added else None
                changed_old[column.name] = _encode(old)
                changed_new[column.name] = _encode(new)
            if not changed_old:
                continue
            if key in self._updated:
                op = self._updated[key]
                for name, value in changed_old.items():
                    op["old"].setdefault(name, value)
                op["new"].update(changed_new)
            else:
                op = {"op": "update", "table": key[0], "pk": self._pk_dict(obj), "old": changed_old, "new": changed_new}
                self._updated[key] = op
                self.ops.append(op)
        for obj in sorted(session.deleted, key=self._rank, reverse=True):
            key = self._key(obj)
            if key in self._inserted:
                # Added and removed within the card: nothing to put back.
                self.ops = [op for op in self.ops if not (op["op"] == "insert" and op["table"] == key[0]
                                                           and tuple(_decode(v) for v in op["pk"].values()) == key[1])]
                continue
            state = inspect(obj)
            values = {}
            for attr in state.mapper.column_attrs:
                column = attr.columns[0]
                if column.table is not state.mapper.local_table:
                    continue
                if attr.key in state.dict:
                    values[column.name] = _encode(state.dict[attr.key])
            prior = self._updated.pop(key, None)
            if prior:
                # Put back what it held before the card changed it, not after.
                values.update(prior["old"])
                self.ops.remove(prior)
            self.ops.append({"op": "delete", "table": key[0], "pk": self._pk_dict(obj), "values": values})

    def log(self) -> Optional[dict]:
        if not self.complete or not self.ops:
            return None
        return {"ops": self.ops}


# ---------------------------------------------------------------------------
# Undoing
# ---------------------------------------------------------------------------

def _table(name: str):
    table = models.Base.metadata.tables.get(name)
    if table is None:
        raise UndoError(f"Unknown table {name}")
    return table


def _where(table, pk: dict):
    return [table.c[name] == _decode(value) for name, value in pk.items()]


def _check(db: DBSession, ops: list) -> None:
    """Refuse if anything the card did has been changed again since."""
    for op in ops:
        table = _table(op["table"])
        row = db.execute(select(table).where(*_where(table, op["pk"]))).mappings().first()
        if op["op"] == "insert" and row is None:
            continue    # already gone; nothing to remove
        if op["op"] == "update":
            if row is None:
                raise UndoError("Something it changed has since been removed")
            for name, value in op["new"].items():
                if isinstance(table.c[name].type, DateTime):
                    continue        # timestamps move on their own
                if not _same(row[name], _decode(value)):
                    raise UndoError("It has been changed again since, so undoing would lose that")
        if op["op"] == "delete" and row is not None:
            raise UndoError("Something it removed has been put back since")


def undo(db: DBSession, log: Optional[dict]) -> int:
    """Put back what a card did. Returns how many rows were restored."""
    ops = (log or {}).get("ops") or []
    if not ops:
        raise UndoError("This one can't be undone")
    _check(db, ops)
    count = 0
    for op in reversed(ops):
        table = _table(op["table"])
        if op["op"] == "insert":
            count += db.execute(table.delete().where(*_where(table, op["pk"]))).rowcount or 0
        elif op["op"] == "update":
            values = {name: _decode(value) for name, value in op["old"].items()}
            count += db.execute(table.update().where(*_where(table, op["pk"])).values(**values)).rowcount or 0
        elif op["op"] == "delete":
            values = {name: _decode(value) for name, value in op["values"].items()}
            db.execute(table.insert().values(**values))
            count += 1
    db.expire_all()
    return count
