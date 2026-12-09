"""Mount port: the only surface a filesystem adapter (WinFsp, FUSE, ProjFS) needs.

Adapters translate OS callbacks to these calls and keep NO file content on disk,
so the Store stays the single source. Core never imports an adapter.
"""
from __future__ import annotations

import pathlib
from dataclasses import dataclass
from typing import Callable, Literal, Protocol

from .core import Store, _hash


@dataclass(frozen=True)
class Stat:
    kind: Literal["document", "view"]
    size: int
    etag: str  # document: head hash; view: hash of rendered bytes
    readonly: bool


class Mount(Protocol):
    def list(self) -> list[str]: ...
    def stat(self, path: str) -> Stat: ...
    def read(self, path: str) -> str: ...
    def write(self, path: str, body: str, base: str | None) -> str:
        """Documents only; raises PermissionError (view) or Conflict (stale base). Returns new etag."""
        ...
    def watch(self, on_change: Callable[[str], None]) -> None:
        """Register an invalidate callback (adapter drops its kernel cache for the path)."""
        ...


class StoreMount:
    """Mount port over a Store. Views render per call; the etag lets adapters cache by validator."""

    def __init__(self, store: Store) -> None:
        self._s = store
        self._subs: list[Callable[[str], None]] = []

    def list(self) -> list[str]:
        return self._s.paths()

    def stat(self, path: str) -> Stat:
        body = self._s.open(path)  # FileNotFoundError if absent
        kind = self._s.kind(path)
        etag = self._s.head(path) if kind == "document" else _hash(body)
        return Stat(kind, len(body.encode()), etag, readonly=kind == "view")

    def read(self, path: str) -> str:
        return self._s.open(path)

    def write(self, path: str, body: str, base: str | None) -> str:
        etag = self._s.write(path, body, base).hash
        for cb in self._subs:
            cb(path)
        return etag

    def watch(self, on_change: Callable[[str], None]) -> None:
        self._subs.append(on_change)


def export(mount: Mount, dest: pathlib.Path) -> int:
    """Materialize the tree to a directory (the no-mount path, for rg/git/transfer). Returns file count."""
    paths = mount.list()
    for p in paths:
        out = dest / p
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(mount.read(p), encoding="utf-8")
    return len(paths)
