"""Mount port: the only surface a filesystem adapter (WinFsp, FUSE, ProjFS) needs.

Adapters translate OS callbacks to these calls and keep NO file content on disk,
so the Store stays the single source. Core never imports an adapter.
"""
from __future__ import annotations

import logging
import pathlib
from dataclasses import dataclass
from typing import Callable, Literal, Protocol

from .core import Store

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Stat:
    kind: Literal["document", "view"]
    size: int
    etag: str  # document: opaque revision ID; view: hash of rendered bytes
    readonly: bool


@dataclass(frozen=True)
class Content:
    """Bytes and the validator they were read under, from one consistent read."""

    etag: str
    body: str


class Mount(Protocol):
    def list(self) -> list[str]: ...
    def stat(self, path: str) -> Stat: ...
    def fetch(self, path: str) -> Content: ...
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
        etag, body = self._s.open_rev(path)
        view = self._s.kind(path) == "view"
        return Stat("view" if view else "document", len(body.encode()), etag, readonly=view)

    def fetch(self, path: str) -> Content:
        return Content(*self._s.open_rev(path))

    def read(self, path: str) -> str:
        return self.fetch(path).body

    def write(self, path: str, body: str, base: str | None) -> str:
        etag = self._s.write(path, body, base).id
        for cb in self._subs:  # the write is committed: a failing watcher must not report failure
            try:
                cb(path)
            except Exception:
                log.exception("mount watcher failed for %s", path)
        return etag

    def watch(self, on_change: Callable[[str], None]) -> None:
        self._subs.append(on_change)


def export(mount: Mount, dest: pathlib.Path) -> int:
    """Copy a quiescent mount into an empty, caller-controlled directory."""
    paths = mount.list()
    relative = []
    for name in paths:
        parts = name.split("/")
        if any(part in ("", ".", "..") or "\\" in part or ":" in part
               or part.endswith((".", " ")) or pathlib.PureWindowsPath(part).is_reserved()
               for part in parts):
            raise ValueError("Not a portable relative mount path")
        relative.append(pathlib.Path(*parts))
    dest.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink() or any(dest.iterdir()):
        raise ValueError("Export requires an empty, caller-controlled directory")
    for name, path in zip(paths, relative):
        out = dest / path
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("x", encoding="utf-8", newline="") as stream:
            stream.write(mount.read(name))
    return len(paths)
