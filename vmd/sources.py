"""Source adapters. Each maps one store's tool output (captured JSON) to flat records.

Live MCP calls belong to the caller, who passes the raw payload in; the mappers stay pure.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Mapping, Sequence

Record = Mapping[str, object]


def _roadmap(payload: Mapping) -> list[Record]:
    return [
        {"lane": lane["lane"], "number": c["number"], "title": c["title"], "column": c["column"]}
        for lane in payload["lanes"]
        for c in lane["cards"]
    ]


def _decisions(payload: Mapping) -> list[Record]:
    return [
        {"date": m["memory"]["created_at"][:10], "text": m["memory"]["content"]}
        for m in payload["memories"]
    ]


MAPPERS: dict[tuple[str, str], Callable[[Mapping], list[Record]]] = {
    ("mill_board", "roadmap"): _roadmap,
    ("remind_me", "decisions"): _decisions,
}


class CapturedSource:
    """Serves a captured tool payload per op through the Source protocol."""

    def __init__(self, name: str, payloads: Mapping[str, Mapping]) -> None:
        self.name, self._payloads = name, payloads

    @classmethod
    def from_files(cls, name: str, files: Mapping[str, Path]) -> "CapturedSource":
        return cls(name, {op: json.loads(p.read_text()) for op, p in files.items()})

    def query(self, op: str, args: Mapping[str, object]) -> Sequence[Record]:
        return MAPPERS[(self.name, op)](self._payloads[op])
