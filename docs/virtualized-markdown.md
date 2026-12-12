# Virtualized markdown: design note (Mill Board #1589)

Status: spike design, 2026-12-09. Recommendation: **GO** for a small crate (`rusty_vmd`), built in the Rust workspace.

## Goal

Markdown that never exists on disk until read. One store is the source of truth; the folder tree is a projection. Two drivers: (1) portability, since one database file copies fast where thousands of small files do not; (2) one authority instead of drifting copies.

## Model

Every path has exactly one kind (make illegal states unrepresentable):

```rust
pub enum Node {
    Document { rev: Rev },          // authored, read-write
    View { def: ViewId },           // rendered, read-only
}
pub struct Rev { pub id: RevId, pub hash: Hash, pub parent: Option<RevId>, pub at: Ts }
```

Versions are first-class from day one: every write appends a revision (unique revision ID, content hash, parent revision ID, timestamp; author in the proposed Rust implementation). "What did this say last Tuesday" is `read_at(path, ts)`.

## Ports (domain has no I/O)

```rust
/// Storage port. The mount, renderer and MCP surface depend only on this.
pub trait Store {
    fn list(&self, prefix: &Path) -> Result<Vec<Entry>>;
    fn read(&self, path: &Path, at: Option<Ts>) -> Result<Doc>;      // Document only
    fn write(&mut self, path: &Path, body: &str, base: RevId) -> Result<Rev>; // CAS on base
    fn view(&self, path: &Path) -> Result<Option<ViewDef>>;
    fn put_view(&mut self, path: &Path, def: ViewDef) -> Result<()>;
    fn snapshot(&self, source: &str) -> Result<Option<Snapshot>>;     // pushed state, see below
    fn put_snapshot(&mut self, source: &str, snap: Snapshot) -> Result<()>;
}

/// Source adapter: turns a store's state into plain records.
pub trait Source {
    fn name(&self) -> &str;
    fn query(&self, q: &Query) -> Result<Vec<Record>>;
}
```

First `Store` adapter: SQLite, single file (tables `node`, `rev`, `view`, `snapshot`). A second adapter (rusty_multimodal_db or multi-store) swaps in without touching the renderer. First `Source` adapters: remind-me (`decisions`, `facts`, `brief`) and Mill Board (`roadmap`, `cards`). Attest later.

## View definition format

TOML, stored as the `view` record. A template plus named queries; the template engine is minijinja (one small dependency, justified: logic-less templates are not enough for loops over grouped records, and writing our own is worse).

```toml
path = "docs/roadmap.md"
template = """
# {{ project }} roadmap
_Rendered {{ now }} from {{ sources | join(", ") }}._
{% for m in milestones %}
## {{ m.name }} ({{ m.done }}/{{ m.total }})
{% for c in m.cards %}- [{{ "x" if c.done else " " }}] #{{ c.number }} {{ c.title }}
{% endfor %}{% endfor %}
## Decisions
{% for d in decisions %}- {{ d.date }}: {{ d.text }}
{% endfor %}
"""

[vars]
project = "virtualized_markdown"

[query.milestones]
source = "mill_board"
op = "roadmap"
args = { project = "virtualized_markdown" }

[query.decisions]
source = "remind_me"
op = "search"
args = { memory_type = "decision", tags = ["virtualized-markdown"], limit = 20 }
```

Rendering is a pure function: `render(def, records) -> String`. Same inputs give the same bytes, so the output hash is a stable etag.

## Where views get data (decision: push, with live fallback)

Live calls on every open make the mount as slow and available as the slowest store. So each `Source` is pulled on a schedule or change event into `snapshot` records, and views render from snapshots. The one copied file then contains everything, which protects driver 1. A view may set `live = true` to bypass the snapshot and accept the latency. Expose the stored observation timestamp and missing/empty state in view metadata. Keep wall-clock-relative ages out of the stable rendered body; clients can compute them for display. The Python prototype refuses to render when a required snapshot is absent and renders an observed empty snapshot normally.

## Surfaces

1. **MCP resources first** (`vmd://docs/roadmap.md`), plus two tools beyond read: `which_governs(path)` returns the document or view that owns a path, and `describe(path)` returns kind, revision, and for views the queries and snapshot ages. This is what makes the single-source promise usable.
2. **Mount later** (FUSE on Linux/macOS, projected-filesystem on Windows). Views report read-only so editors refuse the save. Documents write through `Store::write`; a stale `base` revision ID fails with a conflict rather than overwriting.

## Multi-machine

Copy the file elsewhere and edit on both sides and there are two truths. Decision for v1: **single writer**, enforced by a lock row with owner and lease; other copies open read-only. Merge-able records (rusty_crdt) are the upgrade path, which is why revisions carry parent IDs now, so history is already a DAG.

## Rendered example (from the template above, abridged)

```markdown
# virtualized_markdown roadmap
_Illustrative output from synthetic data._

## Cards
- [next] #1 Draft a moon garden guide (ready)
- [later] #2 Sketch the seed index (backlog)

## Decisions
- 2000-01-01: Use fictional examples in the demo.
```

## Open questions answered

- **First view:** the project roadmap (one Mill Board query, one remind-me query). CLAUDE.md status sections follow once the format settles.
- **Own crate?** Yes. It depends on neither store's internals, only on the `Source` trait. The adapters live in their own modules behind features so remind-me and Mill Board take no dependency on it.
- **Write-back for views:** out of scope. Edit the underlying store.

## Go / no-go

**Go**, with a bounded first milestone: `Store` trait + SQLite adapter, document and view kinds, minijinja renderer, remind-me and Mill Board sources, MCP resource surface. No mount until the ~2 week trial ends. Risks: snapshot staleness confusing readers (mitigated by the footer), and single-writer friction (mitigated by read-only copies). No-go trigger: if the trial shows views are rarely read through the resource surface, stop before building the mount.

## Relation to other work

rusty_doc_view renders Claude Docs from claude.ai and reads no local docs, so there is no overlap. Its `DocRef` has room for a `Local` variant if this yields a local format.

## Spike in this repo

`vmd/` is a stdlib-only Python prototype of the same design (the Rust crate follows in the workspace): `Store` (SQLite, versioned documents, view definitions, snapshots, `describe`), a `Source` protocol, and a pure `render`. Views use a minimal `{{var}}` / `{% each query %}` template instead of minijinja: unknown `{{x}}` stays literal and substituted values are never re-scanned. Tests: `tests/test_vmd.py`.

`vmd/sources.py` maps captured remind-me and Mill Board tool output to records, and `python -m vmd.example` renders `docs/roadmap.md` from fictional, hand-written fixtures in `vmd/fixtures/`. Live MCP calls stay with the caller; the mappers are pure.

Use a fresh disposable SQLite database for this spike; it does not migrate earlier prototype databases. Never check captured responses into this public repository.
