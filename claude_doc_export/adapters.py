"""I/O adapters: a snapshot-directory DocSource and the bundle writer."""
from __future__ import annotations

import json
from pathlib import Path

from .model import Bundle, Doc, Widget, WidgetUnreadable


class SnapshotSource:
    """Reads a captured doc: `<root>/<doc_id>/{title.txt,export.md,export.html,widgets/<node>.json}`.

    The live Docs service is reachable only through Claude's connector tools,
    so the spike works from a snapshot of those tool results.
    """

    def __init__(self, root: Path) -> None:
        self._root = root

    def read_doc(self, doc_id: str) -> Doc:
        base = self._root / doc_id
        return Doc(
            title=(base / "title.txt").read_text(encoding="utf-8").strip(),
            markdown=(base / "export.md").read_text(encoding="utf-8"),
            html=(base / "export.html").read_text(encoding="utf-8"),
        )

    def read_widget(self, node_id: str) -> Widget:
        for path in self._root.glob(f"*/widgets/{node_id}.json"):
            return _parse_widget(node_id, path)
        raise WidgetUnreadable(node_id, "no snapshot file")


def _parse_widget(node_id: str, path: Path) -> Widget:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return Widget(node_id, str(raw["code"]), int(raw["pub"]))
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise WidgetUnreadable(node_id, f"{path.name}: {err!r}") from err


def write_bundle(bundle: Bundle, out_dir: Path) -> None:
    widgets_dir = out_dir / "widgets"
    widgets_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "doc.md").write_text(bundle.markdown, encoding="utf-8")
    for widget in bundle.widgets:
        (widgets_dir / widget.filename).write_text(widget.code, encoding="utf-8")
    (out_dir / "manifest.json").write_text(
        json.dumps(bundle.manifest, indent=2) + "\n", encoding="utf-8"
    )
