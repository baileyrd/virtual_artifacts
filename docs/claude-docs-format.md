# What Claude Docs and artifacts are made of, and what export keeps

Checked 2026-12-08 against live docs through the Docs and Artifact connector tools. Status words: **confirmed**, **corrected**, **unknown**. Where a note disagrees with what was observed here, the observation is recorded as a correction.

## Bottom line

Markdown and HTML export both lose every widget (diagram, chart, motion). A diagram widget is still recoverable: its node holds the whole drawing as a JSX module, readable with the Docs `read` tool (charts are unverified, see the table). Joining export text to widget code needs the node ID, which only the HTML export carries. The spike in this repo does that join, from a hand-captured snapshot of those tool results; no live read has run through the code. Rendering the module to a standalone SVG works (first frame only) and ships as an optional `--svg` step.

## Claims from the Dec 7 voice call

| # | Claim | Status | Evidence |
|---|---|---|---|
| 1 | A doc is a tree of typed blocks, not HTML or Markdown | confirmed | `read` outline returns typed elements: `paragraph` (with `heading`), `list` (`bullet`, `ordered`, `check`), `table`, `codeBlock` (`language`), `embed` (`ref="node/<id>"`, `caption`), chips (`date`, `mention`). Each tab is a file (`application/vnd.claude.page`) pointing at a `prose` node. |
| 2 | Visuals are code modules that draw SVG, chart data kept as attached rows, placed by embed blocks | confirmed for diagrams, unknown for charts | Embed block points at a `widget` node. Charts not exercised: per the Docs guide a chart is a `claude.Visualize` module whose rows sit in the module's `sources`, but a chart can also cite an uploaded file, whose recovery is untested. |
| 3 | Markdown export drops the widget, leaves a one-line placeholder, reports the loss | confirmed, with a correction | Placeholder is `&#91;embedded content: <caption>\]`. It carries the caption only, no node ID. Export note: `code: dropped, construct: widget, count: 1`. |
| 4 | HTML export reports no loss, emits an empty figure with caption and node ID | confirmed | `<figure data-embed="node/<id>"><figcaption>…</figcaption></figure>`, `notes: []`. The only place the node ID appears in any export. |
| 5 | Tested widget is one page-sized module, vector SVG, theme tokens, an ID on every label, a version number | corrected | Module is **JSX**, not SVG: `export default () => <svg …>` with consts and a helper function (the design-doc diagram's code is about 3.5 KB). No image data. Colours are `var(--cds-*)` tokens. Every label has `data-claude-text-id`, groups have `data-claude-anchor`. Version field is `pub` (1). |
| 6 | Motion graphics untested | corrected | Tested with a scratch doc. The widget validator **refuses** SMIL `<animate>` and `<style>` ("not an element widgets may render"). It **accepts** JS animation through `React.useState`, `useEffect` and `setInterval` (published, no diagnostics). So motion is the same widget code with hooks. The guide says "no clock, no random" but the validator does not enforce it. Whether claude.ai plays it live was not observed. |
| 7 | Standalone artifacts are self-contained HTML pages on claude.ai; typed artifacts keep data in their own files | confirmed for web pages, partly for typed | Web pages ("web page, not a Doc") are `index.html` plus optional extra files (one has `dashboard.html` 225 KB and `growth.json` 706 KB). Inline CSS and JS build the SVG at runtime; the only outside reference seen is a Google Fonts link. No animation found in the two read. Typed artifacts differ by type: Docs keep content in the Claude Docs service (not files), the Data type keeps it in the artifact database with the type's own app files. Design, Slides and Sheets storage: unknown. |
| 8 | Nov 30 command dashboard returned access denied | corrected | It is a **Data-type artifact**, not a doc (`type_slug 7dfcf06e…`, `kept_in: database`). The Docs `read` denial is the generic "not a doc you can see" answer. Its files list and database are reachable through the artifact tools; collection names were not discovered. |

## What each content type is, and what export keeps

| Content | Stored as | Markdown keeps | HTML keeps | Recoverable? |
|---|---|---|---|---|
| Prose, headings, lists, task lists | `prose` node blocks | all | all | yes, by export |
| Code | `codeBlock` with language | fenced block | `<pre><code class="language-…">` | yes, by export |
| Table | `table` block | pipe table | `<table>` | yes, by export |
| Date and mention chips | chip atoms inside a paragraph | plain text (`Nov 19, 2026`, `@Nano Hurtz`); export note `kept_as_text` | `<time>` and a `data-atom="mention"` span showing the raw user ID, not the name | partly: name is lost in HTML, ID is not a name |
| SVG diagram widget | `widget` node, JSX module, `pub` version | caption placeholder only, loss reported | empty figure with node ID and caption, loss not reported | **yes**, via `read` of the widget node |
| Chart | `claude.Visualize` widget, rows in `sources` (per guide) | as widget | as widget | likely, **unverified** |
| Animation | widget JSX with React hooks | as widget | as widget | code yes; a static SVG snapshot loses the motion, so ship the module and replay it |
| Standalone HTML artifact | `index.html` and extra files, private to the user | not applicable (no Markdown or HTML export; read files directly) | the file is the artifact | yes, `list_files` and `read_file` |

## Standalone HTML in practice, and other tools

Tested 2026-12-08 with files Nano supplied or that sit in Nano's account.

| Sample | What it is | Result |
|---|---|---|
| Claude artifact "Apprentice Return Replay" | web page, one 510 KB `index.html`, canvas drawing driven by `requestAnimationFrame` and a Play button | Saved file runs with no errors; pressing Play advanced the readout (energy 40 to 22 in 3 s). Lossless. Only outside reference is a Google Fonts link. |
| Gemini Canvas diagram, as a downloaded HTML file | one 160 KB self-contained page: SVG diagram, Prev/Next step buttons, CSS-animated flowing arrows, Gemini's runtime stylesheet inlined | Runs from the saved file with no errors; Next moved to "Step 1 / 4" and the active arrows animated. Lossless. The file arrived wrapped in a markdown code fence, which must be stripped. Only outside references are Google Fonts. |
| Gemini chat, as copied page HTML | the rendered chat page | Text and tables survive. The diagram is only a sandboxed iframe shell on a Google content domain, with no app code in the page. Same loss pattern as a Claude Doc export. |

Reading: where a tool's visual is a self-contained HTML page, saving the file keeps everything, motion included. The loss happens in text exports and page copies, which carry a reference to the visual, not the visual. ChatGPT Canvas is untested (no sample yet); its help page lists PDF, Markdown and Word export for documents only.

## Rendering a widget to SVG

Optional `--svg` flag, approved by Nano 2026-12-08, with react, react-dom and esbuild as dev-only dependencies in `tools/package.json` (run `npm install` there). The `.jsx` stays the master. The `.svg` is a first-frame snapshot, so hook-driven motion is frozen in it; doc.md then embeds the SVG as an image linking to the `.jsx`. A widget that fails to render aborts the export with its node ID.

`tools/render_svg.mjs` transpiles the widget with esbuild, renders it with `react-dom/server`, and adds a `<style>` defining the `--cds-*` tokens (placeholder values, light and dark; the real palette is unknown). Checked on the Desktop viewer design widget (node `89ae88e3-215c`, 5.2 KB SVG out): boxes, arrows, labels and the accent box all present. The motion widget was only rendered for the first frame.

**Widget code is untrusted.** A doc shared by someone else can carry a widget that does anything JavaScript can. The renderer evaluates it in a child node under the permission model: read-only filesystem limited to `tools/` and a temp directory, no child processes, empty environment. Tests show a widget cannot write a file or spawn a process. Node 22's permission model does **not** block the network, so for a hard boundary run `--svg` in a container with no network. The SVG is also stripped of `script`, `foreignObject` and `on*` handlers, as defence in depth.

## Notes for the out-of-scope work (nothing built)

- **Virtualized markdown:** the natural shape is `doc.md` plus a `widgets/` sidecar and a manifest, as the spike writes. The node-to-file map must come from the HTML export, because the Markdown placeholder has no ID. Matching is by order, checked against caption: two embeds with the same caption cannot be told apart, so a swap between them would go unnoticed.
- **rusty_fuse:** a doc maps to one folder (`doc.md`, `widgets/`, `manifest.json`). The widget file is source, so a viewer must render it.
- **Access:** export results reach only the calling Claude session as inline base64. No public HTTP API was found or used, so a live reader outside a Claude session is unproven.
- **Left behind:** one scratch doc, "Export spike: motion widget test (scratch)", created for the motion test. Delete it when convenient.

## Spike

`claude_doc_export/` writes `doc.md`, `widgets/<node>.jsx` (plus `.svg` with `--svg`) and `manifest.json` (node ID to file, version, svg, captions). Parsing and linking are pure; the read sits behind the `DocSource` port, the render behind the `SvgRenderer` port. An unreadable widget, a failed render, an unsafe node ID or a placeholder mismatch aborts with an error naming the cause. Run tests with `python -m unittest discover -s tests -t .`.

Usage: `python -m claude_doc_export [--svg] SNAPSHOT_DIR DOC_ID OUT_DIR`, where `SNAPSHOT_DIR/DOC_ID/` holds `title.txt`, `export.md`, `export.html` (the Docs `export` results for markdown and html, decoded from base64) and `widgets/<node>.json` (`{"code": …, "pub": …}` from the Docs `read` of each widget node). `tests/fixtures/scratch-motion` is a real captured example. Capture is a step inside a Claude session, because the Docs tools only run there. In that session:

1. `export` the tab as markdown and as html; keep each result's `bytes_b64`.
2. `read` the doc outline and note each embed's `ref` (`node/<id>`), then `read` each widget node (`engine: widget`) for its `code` and `pub`.
3. Call `claude_doc_export.adapters.write_snapshot(root, doc_id, title, markdown_b64, html_b64, {node_id: (code, pub)})`, then run the CLI above.
