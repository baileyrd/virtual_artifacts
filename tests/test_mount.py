import tempfile
import unittest
from pathlib import Path

from vmd import Conflict, Store, StoreMount, export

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
