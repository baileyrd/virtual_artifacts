"""I/O adapters: a snapshot-directory DocSource and the bundle writer."""
from __future__ import annotations

import base64
import binascii
import json
import os
import subprocess
import tempfile
from pathlib import Path

from .model import Bundle, Doc, DocUnreadable, RenderFailed, Widget, WidgetUnreadable


class SnapshotSource:
    """Reads a captured doc: `<root>/<doc_id>/{title.txt,export.md,export.html,widgets/<node>.json}`.

    The live Docs service is reachable only through Claude's connector tools,
    so the spike works from a snapshot of those tool results.
    """

    def __init__(self, root: Path) -> None:
        self._root = root

    def read_doc(self, doc_id: str) -> Doc:
        base = self._root / doc_id
        try:
            return Doc(
                title=(base / "title.txt").read_text(encoding="utf-8").strip(),
                markdown=(base / "export.md").read_text(encoding="utf-8"),
                html=(base / "export.html").read_text(encoding="utf-8"),
            )
        except (OSError, UnicodeDecodeError) as err:
            raise DocUnreadable(doc_id, repr(err)) from err

    def read_widget(self, doc_id: str, node_id: str) -> Widget:
        path = self._root / doc_id / "widgets" / f"{node_id}.json"
        if not path.is_file():
            raise WidgetUnreadable(node_id, f"no snapshot file {path}")
        return _parse_widget(node_id, path)


def _parse_widget(node_id: str, path: Path) -> Widget:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        code, pub = raw["code"], raw["pub"]
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise WidgetUnreadable(node_id, f"{path.name}: {err!r}") from err
    if not isinstance(code, str) or type(pub) is not int:
        raise WidgetUnreadable(node_id, f"{path.name}: code must be str and pub int")
    return Widget(node_id, code, pub)


class NodeSvgRenderer:
    """Runs tools/render_svg.mjs; needs `npm install` in tools/ first.

    Widget code is untrusted: the script evaluates it under node's permission
    model with an empty environment. Network is not blocked by that model.
    """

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
                    env={"PATH": os.environ.get("PATH", "")},
                )
            except (OSError, subprocess.TimeoutExpired) as err:
                raise RenderFailed(widget.node_id, repr(err)) from err
            if done.returncode != 0:
                tail = " | ".join(done.stderr.strip().splitlines()[-3:]) or "no output"
                raise RenderFailed(widget.node_id, tail)
            return dst.read_text(encoding="utf-8")


def write_snapshot(
    root: Path, doc_id: str, title: str, markdown_b64: str, html_b64: str,
    widgets: dict[str, tuple[str, int]],
) -> None:
    """Write a SnapshotSource folder from Docs tool results.

    markdown_b64 and html_b64 are the `bytes_b64` fields of the Docs `export`
    results; widgets maps node id to (code, pub) from the Docs `read` of each node.
    """
    base = root / doc_id
    try:
        md, html = (base64.b64decode(v, validate=True).decode("utf-8") for v in (markdown_b64, html_b64))
    except (binascii.Error, UnicodeDecodeError) as err:
        raise DocUnreadable(doc_id, f"export is not base64 utf-8: {err!r}") from err
    (base / "widgets").mkdir(parents=True, exist_ok=True)
    (base / "title.txt").write_text(title + "\n", encoding="utf-8")
    (base / "export.md").write_text(md, encoding="utf-8")
    (base / "export.html").write_text(html, encoding="utf-8")
    for node_id, (code, pub) in widgets.items():
        (base / "widgets" / f"{node_id}.json").write_text(
            json.dumps({"code": code, "pub": pub}, indent=1), encoding="utf-8"
        )


def write_bundle(bundle: Bundle, out_dir: Path) -> None:
    widgets_dir = out_dir / "widgets"
    widgets_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "doc.md").write_text(bundle.markdown, encoding="utf-8")
    for widget in bundle.widgets:
        (widgets_dir / widget.filename).write_text(widget.code, encoding="utf-8")
    for widget in bundle.widgets:
        if widget.node_id in bundle.svgs:
            (widgets_dir / widget.svg_filename).write_text(bundle.svgs[widget.node_id], encoding="utf-8")
    (out_dir / "manifest.json").write_text(
        json.dumps(bundle.manifest, indent=2) + "\n", encoding="utf-8"
    )
