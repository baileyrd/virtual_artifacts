"""Store port + SQLite adapter, Source port, and a pure renderer.

Every path is a document (authored, versioned, read-write) or a view (rendered, read-only).
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from uuid import uuid4
from dataclasses import dataclass
from typing import Mapping, Protocol, Sequence

Record = Mapping[str, object]


class Conflict(Exception):
    """A write's base revision is not the current head."""


class Source(Protocol):
    """Adapter over an external store (remind-me, Mill Board, ...)."""

    name: str

    def query(self, op: str, args: Mapping[str, object]) -> Sequence[Record]: ...


class MissingSnapshot(LookupError):
    """The view has not yet received a required snapshot."""


@dataclass(frozen=True)
class Rev:
    id: str
    hash: str
    parent: str | None
    at: float


_SCHEMA = """
CREATE TABLE IF NOT EXISTS rev(path TEXT, id TEXT UNIQUE, hash TEXT, parent TEXT, at REAL, body TEXT);
CREATE TABLE IF NOT EXISTS view(path TEXT PRIMARY KEY, def TEXT);
CREATE TABLE IF NOT EXISTS snapshot(source TEXT, op TEXT, args TEXT, at REAL, rows TEXT,
                                    PRIMARY KEY(source, op, args));
"""


def _hash(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()


class Store:
    """Single-file SQLite store. The mount/MCP surface depends only on these methods."""

    def __init__(self, db: str = ":memory:") -> None:
        self._db = sqlite3.connect(db)
        self._db.executescript(_SCHEMA)

    def kind(self, path: str) -> str | None:
        if self._db.execute("SELECT 1 FROM view WHERE path=?", (path,)).fetchone():
            return "view"
        if self._db.execute("SELECT 1 FROM rev WHERE path=?", (path,)).fetchone():
            return "document"
        return None

    def paths(self) -> list[str]:
        """Every path, documents and views, sorted."""
        q = "SELECT path FROM view UNION SELECT path FROM rev ORDER BY 1"
        return [r[0] for r in self._db.execute(q)]

    def document_head(self, path: str) -> tuple[str, str]:
        """Return the revision ID and body from the same SQLite row."""
        row = self._db.execute(
            "SELECT id, body FROM rev WHERE path=? ORDER BY rowid DESC LIMIT 1",
            (path,),
        ).fetchone()
        if row is None:
            raise FileNotFoundError(path)
        return row[0], row[1]

    def head(self, path: str) -> str | None:
        row = self._db.execute(
            "SELECT id FROM rev WHERE path=? ORDER BY rowid DESC LIMIT 1", (path,)
        ).fetchone()
        return row[0] if row else None

    def write(self, path: str, body: str, base: str | None, now: float | None = None) -> Rev:
        # Serialize the head check and append across independent Store instances.
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            if self.kind(path) == "view":
                raise PermissionError(f"{path} is a view (read-only)")
            current = self.head(path)
            if current != base:
                raise Conflict(f"{path}: base {base!r} is not head {current!r}")
            rev = Rev(uuid4().hex, _hash(body), base, time.time() if now is None else now)
            self._db.execute(
                "INSERT INTO rev (path,id,hash,parent,at,body) VALUES (?,?,?,?,?,?)",
                (path, rev.id, rev.hash, rev.parent, rev.at, body),
            )
        return rev

    def read(self, path: str, at: float | None = None) -> str:
        """Document body, optionally as of a timestamp."""
        sql, args = "SELECT body FROM rev WHERE path=?", [path]
        if at is not None:
            sql, args = sql + " AND at<=?", [path, at]
        row = self._db.execute(sql + " ORDER BY rowid DESC LIMIT 1", args).fetchone()
        if row is None:
            raise FileNotFoundError(path)
        return row[0]

    def put_view(self, path: str, definition: Mapping[str, object]) -> None:
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            if self.kind(path) == "document":
                raise ValueError(f"{path} is a document")
            self._db.execute("INSERT OR REPLACE INTO view VALUES (?,?)", (path, json.dumps(definition)))

    def view(self, path: str) -> Mapping[str, object]:
        row = self._db.execute("SELECT def FROM view WHERE path=?", (path,)).fetchone()
        if row is None:
            raise FileNotFoundError(path)
        return json.loads(row[0])

    def snapshot(self, source: Source, op: str, args: Mapping[str, object], now: float | None = None) -> None:
        """Pull a source into local records so views render without live calls."""
        rows = json.dumps(list(source.query(op, args)))
        self._db.execute(
            "INSERT OR REPLACE INTO snapshot VALUES (?,?,?,?,?)",
            (source.name, op, json.dumps(args, sort_keys=True), time.time() if now is None else now, rows),
        )
        self._db.commit()

    def rows(self, source: str, op: str, args: Mapping[str, object]) -> list[Record]:
        row = self._db.execute(
            "SELECT rows FROM snapshot WHERE source=? AND op=? AND args=?",
            (source, op, json.dumps(args, sort_keys=True)),
        ).fetchone()
        if row is None:
            raise MissingSnapshot(f"{source}:{op} has no snapshot for this query")
        return json.loads(row[0])

    def describe(self, path: str) -> dict[str, object]:
        """Agent-facing: is this authored or a view, and from which queries."""
        kind = self.kind(path)
        if kind == "view":
            queries = self.view(path)["queries"]
            snapshots = {}
            for name, query in queries.items():
                row = self._db.execute(
                    "SELECT at, rows FROM snapshot WHERE source=? AND op=? AND args=?",
                    (query["source"], query["op"], json.dumps(query.get("args", {}), sort_keys=True)),
                ).fetchone()
                snapshots[name] = (
                    {"state": "missing", "observed_at": None}
                    if row is None else
                    {"state": "ready" if json.loads(row[1]) else "empty", "observed_at": row[0]}
                )
            return {"kind": "view", "queries": queries, "snapshots": snapshots}
        if kind == "document":
            return {"kind": "document", "head": self.head(path)}
        raise FileNotFoundError(path)

    def open(self, path: str) -> str:
        """The single read entry point: document body or rendered view."""
        return self.open_rev(path)[1]

    def open_rev(self, path: str) -> tuple[str, str]:
        """(etag, body) from one consistent read: document revision ID, or view content hash."""
        if self.kind(path) != "view":
            return self.document_head(path)
        self._db.execute("BEGIN")  # one read snapshot across every query the view renders
        try:
            body = render(self.view(path), self.rows)
        finally:
            self._db.rollback()
        return _hash(body), body


_LOOP = re.compile(r"\{% each (\w+) %\}(.*?)\{% end %\}", re.S)
_VAR = re.compile(r"\{\{ ?([\w.]+) ?\}\}")


def _fill(text: str, ctx: Record) -> str:
    """Substitute known `{{name}}`; unknown placeholders stay verbatim (they are literal text)."""
    return _VAR.sub(lambda m: str(ctx[m[1]]) if m[1] in ctx else m[0], text)


def render(definition: Mapping[str, object], rows) -> str:
    """Pure: definition + snapshot rows -> markdown. `{% each q %}...{% end %}` loops a query.

    Single pass: substituted values are never re-scanned, and unknown `{{x}}` or
    `{% each x %}` are kept as literal text rather than erased.
    """
    queries = definition.get("queries", {})
    variables = definition.get("vars", {})
    template = definition["template"]
    out: list[str] = []
    pos = 0
    for m in _LOOP.finditer(template):
        out.append(_fill(template[pos:m.start()], variables))
        pos = m.end()
        if m[1] not in queries:
            out.append(m[0])
            continue
        q = queries[m[1]]
        out.extend(_fill(m[2], {**variables, **r}) for r in rows(q["source"], q["op"], q.get("args", {})))
    out.append(_fill(template[pos:], variables))
    return "".join(out)
