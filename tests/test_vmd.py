import unittest

from vmd import Conflict, MissingSnapshot, Store


class FakeSource:
    name = "mill_board"

    def __init__(self) -> None:
        self.rows = [{"number": 1, "title": "Spike"}]

    def query(self, op, args):
        return self.rows


VIEW = {
    "template": "# {{project}}\n{% each cards %}- #{{number}} {{title}}\n{% end %}",
    "vars": {"project": "vmd"},
    "queries": {"cards": {"source": "mill_board", "op": "cards", "args": {}}},
}


class StoreTest(unittest.TestCase):
    def test_document_versions_and_time_travel(self):
        s = Store()
        r1 = s.write("a.md", "one", None, now=1)
        s.write("a.md", "two", r1.id, now=2)
        self.assertEqual(s.open("a.md"), "two")
        self.assertEqual(s.read("a.md", at=1), "one")

    def test_stale_base_conflicts(self):
        s = Store()
        s.write("a.md", "one", None)
        with self.assertRaises(Conflict):
            s.write("a.md", "two", None)

    def test_view_renders_from_snapshot_and_is_read_only(self):
        s, src = Store(), FakeSource()
        s.put_view("roadmap.md", VIEW)
        s.snapshot(src, "cards", {})
        self.assertEqual(s.open("roadmap.md"), "# vmd\n- #1 Spike\n")
        with self.assertRaises(PermissionError):
            s.write("roadmap.md", "x", None)
        self.assertEqual(s.describe("roadmap.md")["kind"], "view")

    def test_path_cannot_be_both_kinds(self):
        s = Store()
        s.write("a.md", "x", None)
        with self.assertRaises(ValueError):
            s.put_view("a.md", VIEW)

    def test_missing_path(self):
        with self.assertRaises(FileNotFoundError):
            Store().open("nope.md")



class ExampleTest(unittest.TestCase):
    def test_roadmap_renders_from_synthetic_data(self):
        from vmd.example import build

        out = build().open("docs/roadmap.md")
        self.assertIn("- [next] #1 Draft a moon garden guide", out)
        self.assertIn("- [later] #2 Sketch the seed index", out)
        self.assertIn("- 2000-01-01: Use fictional examples", out)

    def test_restoring_old_content_does_not_reuse_its_revision(self):
        s = Store()
        first = s.write("a.md", "A", None, now=1)
        second = s.write("a.md", "B", first.id, now=2)
        restored = s.write("a.md", "A", second.id, now=3)
        self.assertEqual(first.hash, restored.hash)
        self.assertNotEqual(first.id, restored.id)
        self.assertEqual(restored.parent, second.id)
        with self.assertRaises(Conflict):
            s.write("a.md", "stale", first.id)
        self.assertEqual(s.open("a.md"), "A")

    def test_missing_snapshot_is_not_conflated_with_empty(self):
        s, src = Store(), FakeSource()
        s.put_view("roadmap.md", VIEW)
        with self.assertRaises(MissingSnapshot):
            s.open("roadmap.md")
        self.assertEqual(s.describe("roadmap.md")["snapshots"]["cards"]["state"], "missing")
        src.rows = []
        s.snapshot(src, "cards", {}, now=123)
        self.assertEqual(s.open("roadmap.md"), "# vmd\n")
        self.assertEqual(
            s.describe("roadmap.md")["snapshots"]["cards"],
            {"state": "empty", "observed_at": 123.0},
        )


if __name__ == "__main__":
    unittest.main()
