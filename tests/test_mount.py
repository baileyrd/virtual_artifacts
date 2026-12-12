import tempfile
import unittest
from pathlib import Path

from vmd import Conflict, Content, Store, StoreMount, export

VIEW = {"template": "# {{p}}\n", "vars": {"p": "x"}, "queries": {}}


def mount() -> StoreMount:
    s = Store()
    s.write("docs/a.md", "one", None)
    s.put_view("docs/roadmap.md", VIEW)
    return StoreMount(s)


class MountTest(unittest.TestCase):
    def test_stat_kinds(self):
        m = mount()
        self.assertTrue(m.stat("docs/roadmap.md").readonly)
        a = m.stat("docs/a.md")
        self.assertFalse(a.readonly)
        self.assertEqual(a.size, 3)

    def test_view_etag_is_stable_until_content_changes(self):
        m = mount()
        self.assertEqual(m.stat("docs/roadmap.md").etag, m.stat("docs/roadmap.md").etag)

    def test_write_checks_base_notifies_and_rejects_views(self):
        m, seen = mount(), []
        m.watch(seen.append)
        base = m.stat("docs/a.md").etag
        etag = m.write("docs/a.md", "two", base)
        self.assertEqual(m.stat("docs/a.md").etag, etag)
        self.assertEqual(seen, ["docs/a.md"])
        back = m.write("docs/a.md", "one", etag)
        self.assertNotEqual(base, back)
        self.assertEqual(m.stat("docs/a.md").etag, back)
        self.assertEqual(m.read("docs/a.md"), "one")
        with self.assertRaises(Conflict):
            m.write("docs/a.md", "three", base)
        with self.assertRaises(PermissionError):
            m.write("docs/roadmap.md", "x", None)

    def test_fetch_etag_matches_returned_bytes(self):
        m = mount()
        first = m.fetch("docs/a.md")
        m.write("docs/a.md", "two", first.etag)
        again = m.fetch("docs/a.md")
        self.assertEqual((first.body, again.body), ("one", "two"))
        self.assertNotEqual(first.etag, again.etag)
        self.assertEqual(again.etag, m.stat("docs/a.md").etag)
        v = m.fetch("docs/roadmap.md")
        self.assertEqual(v.etag, m.stat("docs/roadmap.md").etag)

    def test_two_handles_each_keep_their_own_base(self):
        m = mount()
        a = m.fetch("docs/a.md")  # handle 1 opens A
        m.write("docs/a.md", "B", m.stat("docs/a.md").etag)  # stat observes A; B lands
        b = m.fetch("docs/a.md")  # handle 2 opens after B
        self.assertEqual(b.body, "B")
        self.assertEqual(b.etag, m.stat("docs/a.md").etag)
        self.assertNotEqual(a.etag, b.etag)
        with self.assertRaises(Conflict):  # handle 1 holds A's bytes and A's etag
            m.write("docs/a.md", "from-1", a.etag)
        m.write("docs/a.md", "from-2", b.etag)
        self.assertEqual(m.read("docs/a.md"), "from-2")

    def test_failing_watcher_does_not_mask_committed_write(self):
        m, seen = mount(), []

        def boom(path):
            raise RuntimeError("watcher down")

        m.watch(boom)
        m.watch(seen.append)
        base = m.stat("docs/a.md").etag
        with self.assertLogs("vmd.mount", "ERROR"):
            etag = m.write("docs/a.md", "two", base)
        self.assertEqual(m.fetch("docs/a.md"), Content(etag, "two"))
        self.assertEqual(seen, ["docs/a.md"])
        with self.assertRaises(Conflict):  # the retry a false failure would invite
            m.write("docs/a.md", "two", base)

    def test_view_render_reads_one_snapshot(self):
        class Src:
            name = "s"

            def __init__(self, n): self.n = n

            def query(self, op, args): return [{"n": self.n}]

        with tempfile.TemporaryDirectory() as d:
            db = str(Path(d) / "s.db")
            s, other = Store(db), Store(db)
            s._db.execute("PRAGMA journal_mode=WAL")
            s.put_view("v.md", {"template": "{% each a %}{{n}}{% end %}|{% each b %}{{n}}{% end %}",
                                "queries": {k: {"source": "s", "op": k} for k in "ab"}})
            for op in "ab":
                s.snapshot(Src(1), op, {})
            real, calls = s.rows, []

            def racing(*args):  # a writer lands between the view's two queries
                calls.append(args)
                if len(calls) == 1:
                    other.snapshot(Src(2), "b", {})
                return real(*args)

            s.rows = racing
            m = StoreMount(s)
            fetched = m.fetch("v.md")
            self.assertEqual(fetched.body, "1|1")
            s.rows = real
            self.assertEqual(m.fetch("v.md").body, "1|2")

    def test_missing_path(self):
        with self.assertRaises(FileNotFoundError):
            mount().stat("nope.md")

    def test_export_materializes_tree(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(export(mount(), Path(d)), 2)
            self.assertEqual((Path(d) / "docs/a.md").read_text(), "one")
            self.assertEqual((Path(d) / "docs/roadmap.md").read_text(), "# x\n")

    def test_export_refuses_nonempty_destination(self):
        with tempfile.TemporaryDirectory() as d:
            existing = Path(d) / "keep.md"
            existing.write_text("untouched", encoding="utf-8")
            with self.assertRaises(ValueError):
                export(mount(), Path(d))
            self.assertEqual(existing.read_text(encoding="utf-8"), "untouched")

    def test_export_validates_all_paths_before_writing(self):
        store = Store()
        store.write("ok.md", "fixture", None)
        store.write("../outside.md", "fixture", None)
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "export"
            with self.assertRaises(ValueError):
                export(StoreMount(store), dest)
            self.assertFalse(dest.exists())
