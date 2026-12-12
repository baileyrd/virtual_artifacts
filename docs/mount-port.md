# Mount port: filesystem as a swappable adapter (Mill Board #1590)

Status: design + spike, 2026-12-09. Builds on `docs/virtualized-markdown.md` (#1589). Spike: `vmd/mount.py`, `tests/test_mount.py`.

## Decisions

1. **Port, not a dependency.** `Mount` (list, stat, fetch, read, write, watch) sits over `Store`; core never imports an adapter. `StoreMount` is the only implementation the core ships. Adapters are separate modules/crates that translate OS callbacks to these calls.
2. **Windows first: WinFsp.** Rule from Nano (2026-12-09): one authoritative source. WinFsp serves reads and writes through callbacks and keeps nothing on disk, like FUSE. ProjFS hydrates content onto disk on first read and keeps it, so a local edit makes a second source. ProjFS stays a candidate only if spike #1613 shows hydrate-then-evict with write-back and no divergence; until then it is not built. Linux FUSE is the follow-on card, and because WinFsp is FUSE-shaped the same port serves both.
3. **Freshness: render on open, validate by etag.** `fetch`/`stat` return an etag (opaque document revision ID; view = hash of rendered bytes) so the adapter can cache by validator and drop entries via `watch`. No tree-wide snapshot by default: views already render from stored snapshots (#1589), so an open is local and cheap. A view's render runs in one SQLite read transaction, so its queries come from one stored state; that pins stored data only, not the upstream observation times (each snapshot keeps its own `observed_at`, see `describe`).
4. **Tools that walk the tree (rg, git) use `export`.** `export(mount, dir)` materializes a best-effort copy into an empty, caller-controlled directory. Quiesce writers for a consistent copy; the spike does not pin a snapshot. A failed export can leave a partial copy. Do not use it as a source. A walk through the live mount works but renders every view; acceptable at expected sizes, revisit if a trial shows otherwise.
5. **Write path: staged CAS.** The adapter buffers a handle's writes and calls `write(path, body, base_etag)` once on flush/close, with `base` taken from the `fetch` that served the handle's content. An open handle keeps that body and etag together; `stat` is metadata only and is never the edit base (it can observe a newer revision than the bytes the handle holds). A new handle calls `fetch` again, so it gets the current body with its own etag, and an older handle still conflicts on write. A stale base raises `Conflict` (adapter maps to a sharing/IO error); a view raises `PermissionError` (maps to read-only, so editors refuse the save). Last-writer-wins is never silent.

## Port

```python
class Mount(Protocol):
    def list(self) -> list[str]
    def stat(self, path) -> Stat            # kind, size, etag, readonly
    def fetch(self, path) -> Content        # etag + body from one consistent read; the edit base
    def read(self, path) -> str             # fetch(path).body
    def write(self, path, body, base) -> str  # documents only; returns new etag
    def watch(self, on_change) -> None      # invalidate hook
```

Text only for now (markdown). Directory entries are implied by path prefixes; the adapter synthesizes them.

## Risks / open

- WinFsp needs a kernel driver install (admin) and has its own license terms (GPLv3 with a FLOSS exception; confirm fit). NIPR/SIPR approvability is unknown (already noted on rusty_fuse).
- Editors write via temp-file + rename; the adapter must map rename-over to one CAS write. Needs a hands-on trial on Windows.
- Rust: the real port is a trait in `rusty_vmd`; adapters (`winfsp` via rusty_fuse's Windows backend or direct) are a follow-on. No new dependency is added here.

## Next cards

1. WinFsp adapter spike on Nano's Windows machine (hands-on; blocked on hardware).
2. FUSE adapter (WSL2 raw `/dev/fuse` is GO per spike B #1615).
3. Close #1613 with the single-source verdict.
