import json
import tempfile
import unittest
from pathlib import Path

from claude_doc_export import (
    Doc, PlaceholderMismatch, RenderFailed, Widget, WidgetUnreadable, export_doc, parse_embeds,
)
from claude_doc_export.adapters import SnapshotSource, write_bundle
from claude_doc_export.cli import main

HAS_RENDERER = (Path(__file__).parent.parent / "tools" / "node_modules").is_dir()

FIXTURES = Path(__file__).parent / "fixtures"

HTML_ONE = '<p>a</p><figure data-embed="node/n1"><figcaption>arch &amp; flow</figcaption></figure>'
MD_ONE = "a\n\n&#91;embedded content: arch & flow\\]\n"


class FakeSource:
    def __init__(self, doc: Doc, widgets: dict[str, Widget]) -> None:
        self.doc, self.widgets = doc, widgets

    def read_doc(self, doc_id: str) -> Doc:
        return self.doc

    def read_widget(self, node_id: str) -> Widget:
        if node_id not in self.widgets:
            raise WidgetUnreadable(node_id, "denied")
        return self.widgets[node_id]


class ExportTests(unittest.TestCase):
    def test_happy_path_links_widget_and_maps_manifest(self) -> None:
        source = FakeSource(Doc("T", MD_ONE, HTML_ONE), {"n1": Widget("n1", "CODE", 3)})
        bundle = export_doc(source, "d1")
        self.assertEqual(bundle.markdown, "a\n\n[arch & flow](widgets/n1.jsx)\n")
        self.assertEqual(
            bundle.manifest["widgets"],
            {"n1": {"file": "widgets/n1.jsx", "version": 3, "caption": "arch & flow"}},
        )
        self.assertEqual([w.code for w in bundle.widgets], ["CODE"])

    def test_doc_without_widgets_passes_through(self) -> None:
        md = "# Title\n\nJust text.\n"
        bundle = export_doc(FakeSource(Doc("T", md, "<p>Just text.</p>"), {}), "d1")
        self.assertEqual(bundle.markdown, md)
        self.assertEqual(bundle.widgets, ())
        self.assertEqual(bundle.manifest["widgets"], {})

    def test_unreadable_widget_fails_loudly(self) -> None:
        source = FakeSource(Doc("T", MD_ONE, HTML_ONE), {})
        with self.assertRaisesRegex(WidgetUnreadable, "node/n1"):
            export_doc(source, "d1")

    def test_mismatched_placeholders_fail_loudly(self) -> None:
        source = FakeSource(Doc("T", "no placeholder here\n", HTML_ONE), {"n1": Widget("n1", "C", 1)})
        with self.assertRaises(PlaceholderMismatch):
            export_doc(source, "d1")

    def test_caption_mismatch_fails_loudly(self) -> None:
        md = "&#91;embedded content: other\\]\n"
        source = FakeSource(Doc("T", md, HTML_ONE), {"n1": Widget("n1", "C", 1)})
        with self.assertRaises(PlaceholderMismatch):
            export_doc(source, "d1")

    def test_svg_snapshot_is_embedded_and_mapped(self) -> None:
        class Fake:
            def render(self, widget: Widget) -> str:
                return "<svg/>"

        source = FakeSource(Doc("T", MD_ONE, HTML_ONE), {"n1": Widget("n1", "C", 2)})
        bundle = export_doc(source, "d1", Fake())
        self.assertEqual(bundle.markdown, "a\n\n[![arch & flow](widgets/n1.svg)](widgets/n1.jsx)\n")
        self.assertEqual(bundle.svgs, {"n1": "<svg/>"})
        self.assertEqual(bundle.manifest["widgets"]["n1"]["svg"], "widgets/n1.svg")

    def test_render_failure_fails_loudly(self) -> None:
        class Broken:
            def render(self, widget: Widget) -> str:
                raise RenderFailed(widget.node_id, "boom")

        source = FakeSource(Doc("T", MD_ONE, HTML_ONE), {"n1": Widget("n1", "C", 1)})
        with self.assertRaisesRegex(RenderFailed, "node/n1"):
            export_doc(source, "d1", Broken())

    def test_parse_embeds_ignores_non_node_figures(self) -> None:
        page = '<figure><figcaption>plain</figcaption></figure>' + HTML_ONE
        self.assertEqual([e.node_id for e in parse_embeds(page)], ["n1"])


class SnapshotTests(unittest.TestCase):
    def test_real_export_round_trip_on_disk(self) -> None:
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(main([str(FIXTURES), "scratch-motion", out]), 0)
            out_dir = Path(out)
            self.assertIn("(widgets/b072e4a5-ef7e.jsx)", (out_dir / "doc.md").read_text())
            manifest = json.loads((out_dir / "manifest.json").read_text())
            self.assertEqual(manifest["widgets"]["b072e4a5-ef7e"]["version"], 1)
            self.assertIn("useState", (out_dir / "widgets/b072e4a5-ef7e.jsx").read_text())

    @unittest.skipUnless(HAS_RENDERER, "run `npm install` in tools/ first")
    def test_real_svg_render(self) -> None:
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(main(["--svg", str(FIXTURES), "scratch-motion", out]), 0)
            svg = (Path(out) / "widgets/b072e4a5-ef7e.svg").read_text()
            self.assertTrue(svg.startswith("<svg"))
            self.assertIn("A dot moves across a line", svg)

    @unittest.skipUnless(HAS_RENDERER, "run `npm install` in tools/ first")
    def test_invalid_widget_code_is_reported_by_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "d" / "widgets").mkdir(parents=True)
            for name, text in (("title.txt", "T"), ("export.md", MD_ONE), ("export.html", HTML_ONE)):
                (root / "d" / name).write_text(text)
            (root / "d" / "widgets" / "n1.json").write_text(json.dumps({"code": "export default (", "pub": 1}))
            self.assertEqual(main(["--svg", str(root), "d", str(root / "out")]), 1)

    def test_corrupt_widget_file_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "d" / "widgets").mkdir(parents=True)
            (root / "d" / "widgets" / "n1.json").write_text("{not json")
            with self.assertRaises(WidgetUnreadable):
                SnapshotSource(root).read_widget("n1")

    def test_cli_exit_code_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d = root / "d"
            d.mkdir()
            (d / "title.txt").write_text("T")
            (d / "export.md").write_text(MD_ONE)
            (d / "export.html").write_text(HTML_ONE)
            self.assertEqual(main([str(root), "d", str(root / "out")]), 1)


if __name__ == "__main__":
    unittest.main()
