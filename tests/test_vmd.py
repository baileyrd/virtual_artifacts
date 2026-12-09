import unittest

from vmd import Conflict, Store


class FakeSource:
    name = "mill_board"

    def __init__(self) -> None:
        self.rows = [{"number": 1589, "title": "Spike"}]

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
        s.write("a.md", "two", r1.hash, now=2)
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
        self.assertEqual(s.open("roadmap.md"), "# vmd\n- #1589 Spike\n")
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


if __name__ == "__main__":
    unittest.main()


class ExampleTest(unittest.TestCase):
    def test_roadmap_renders_from_captured_real_data(self):
        from vmd.example import build

        out = build().open("docs/roadmap.md")
        self.assertIn("- [next] #1589 Design spike", out)
        self.assertIn("- [later] #1590", out)
        self.assertIn("- 2026-12-08: Design decision", out)
