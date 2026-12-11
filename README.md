# virtual_artifacts

Findings on how Claude Docs and artifacts are stored: [docs/claude-docs-format.md](docs/claude-docs-format.md).
Spike exporter: `python -m claude_doc_export [--svg] SNAPSHOT_DIR DOC_ID OUT_DIR` (stdlib only; `--svg` needs `npm install` in `tools/` and runs widget code in a sandbox, see the findings page; tests: `python -m unittest discover -s tests -t .`).

## Capabilities

- `claude-doc-export`: Spike exporter that turns a Claude Doc snapshot into files, with optional SVG widgets
- `docs-format-findings`: Documented findings on how Claude Docs and artifacts are stored
