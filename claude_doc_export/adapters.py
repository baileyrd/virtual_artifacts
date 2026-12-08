"""I/O adapters: a snapshot-directory DocSource and the bundle writer."""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from .model import Bundle, Doc, RenderFailed, Widget, WidgetUnreadable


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


class NodeSvgRenderer:
    """Runs tools/render_svg.mjs; needs `npm install` in tools/ first."""

    def __init__(self, script: Path) -> None:
        self._script = script

    def render(self, widget: Widget) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp, "w.jsx"), Path(tmp, "w.svg")
            src.write_text(widget.code, encoding="utf-8")
            try:
                done = subprocess.run(
                    ["node", str(self._script), str(src), str(dst)],
                    capture_output=True, text=True, timeout=60, check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as err:
                raise RenderFailed(widget.node_id, repr(err)) from err
            if done.returncode != 0:
                last = (done.stderr.strip().splitlines() or ["no output"])[-1]
                raise RenderFailed(widget.node_id, last)
            return dst.read_text(encoding="utf-8")


def write_bundle(bundle: Bundle, out_dir: Path) -> None:
    widgets_dir = out_dir / "widgets"
    widgets_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "doc.md").write_text(bundle.markdown, encoding="utf-8")
    for widget in bundle.widgets:
        (widgets_dir / widget.filename).write_text(widget.code, encoding="utf-8")
    for node_id, svg in bundle.svgs.items():
        (widgets_dir / f"{node_id}.svg").write_text(svg, encoding="utf-8")
    (out_dir / "manifest.json").write_text(
        json.dumps(bundle.manifest, indent=2) + "\n", encoding="utf-8"
    )
