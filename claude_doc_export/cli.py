"""`python -m claude_doc_export SNAPSHOT_DIR DOC_ID OUT_DIR`"""
from __future__ import annotations

import sys
from pathlib import Path

from .adapters import SnapshotSource, write_bundle
from .core import export_doc
from .model import ExportError


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: claude_doc_export SNAPSHOT_DIR DOC_ID OUT_DIR", file=sys.stderr)
        return 2
    root, doc_id, out = Path(argv[0]), argv[1], Path(argv[2])
    try:
        bundle = export_doc(SnapshotSource(root), doc_id)
    except ExportError as err:
        print(f"export failed: {err}", file=sys.stderr)
        return 1
    write_bundle(bundle, out)
    print(f"wrote {out}: doc.md, {len(bundle.widgets)} widget(s), manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
