"""`python -m claude_doc_export [--svg] SNAPSHOT_DIR DOC_ID OUT_DIR`"""
from __future__ import annotations

import sys
from pathlib import Path

from .adapters import NodeSvgRenderer, SnapshotSource, write_bundle
from .core import export_doc
from .model import ExportError

_SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "render_svg.mjs"


def main(argv: list[str]) -> int:
    svg = "--svg" in argv
    args = [a for a in argv if a != "--svg"]
    if len(args) != 3:
        print("usage: claude_doc_export [--svg] SNAPSHOT_DIR DOC_ID OUT_DIR", file=sys.stderr)
        return 2
    root, doc_id, out = Path(args[0]), args[1], Path(args[2])
    if svg:
        print("--svg: widget code is untrusted and will be evaluated in a node sandbox (no network block)", file=sys.stderr)
    renderer = NodeSvgRenderer(_SCRIPT) if svg else None
    try:
        bundle = export_doc(SnapshotSource(root), doc_id, renderer)
        write_bundle(bundle, out)
    except (ExportError, OSError) as err:
        print(f"export failed: {err}", file=sys.stderr)
        return 1
    print(f"wrote {out}: doc.md, {len(bundle.widgets)} widget(s), {len(bundle.svgs)} svg, manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
