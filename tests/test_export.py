import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from claude_doc_export import (
    Doc, DocUnreadable, InvalidNodeId, PlaceholderMismatch, RenderFailed, Widget,
    WidgetUnreadable, export_doc, parse_embeds,
)
import base64

from claude_doc_export.adapters import SnapshotSource, write_snapshot
from claude_doc_export.cli import main

ROOT = Path(__file__).parent
FIXTURES = ROOT / "fixtures"


def _renderer_works() -> bool:
    tools = ROOT.parent / "tools"
    if not (tools / "node_modules").is_dir() or not shutil.which("node"):
        return False
    return subprocess.run(
        ["node", "-e", "import('esbuild').then(()=>0)"], cwd=tools, capture_output=True
    ).returncode == 0


HAS_RENDERER = _renderer_works()


def fig(node_id: str, caption: str) -> str:
    return f'<figure data-embed="node/{node_id}"><figcaption>{caption}</figcaption></figure>'


HTML_ONE = "<p>a</p>" + fig("n1", "arch &amp; flow")
MD_ONE = "a\n\n&#91;embedded content: arch & flow\\]\n"


class FakeSource:
    def __init__(self, doc: Doc, widgets: dict[str, Widget]) -> None:
        self.doc, self.widgets = doc, widgets

    def read_doc(self, doc_id: str) -> Doc:
        return self.doc

    def read_widget(self, doc_id: str, node_id: str) -> Widget:
        if node_id not in self.widgets:
            raise WidgetUnreadable(node_id, "denied")
        return self.widgets[node_id]


def export(md: str, html: str, widgets: dict[str, Widget] | None = None, renderer=None):
    return export_doc(FakeSource(Doc("T", md, html), widgets or {}), "d1", renderer)


def w(node_id: str, version: int = 1) -> Widget:
    return Widget(node_id, f"CODE-{node_id}", version)


class ExportTests(unittest.TestCase):
    def test_happy_path_links_widget_and_maps_manifest(self) -> None:
        bundle = export(MD_ONE, HTML_ONE, {"n1": w("n1", 3)})
        self.assertEqual(bundle.markdown, "a\n\n[arch & flow](widgets/n1.jsx)\n")
        self.assertEqual(
            bundle.manifest["widgets"],
            {"n1": {"file": "widgets/n1.jsx", "version": 3, "captions": ["arch & flow"]}},
        )
        self.assertEqual([x.code for x in bundle.widgets], ["CODE-n1"])

    def test_doc_without_widgets_passes_through(self) -> None:
        md = "# Title\n\nJust text.\n"
        bundle = export(md, "<p>Just text.</p>")
        self.assertEqual(bundle.markdown, md)
        self.assertEqual(bundle.widgets, ())
        self.assertEqual(bundle.manifest["widgets"], {})

    def test_unreadable_widget_fails_loudly(self) -> None:
        with self.assertRaisesRegex(WidgetUnreadable, "node/n1"):
            export(MD_ONE, HTML_ONE)

    def test_several_embeds_link_in_order(self) -> None:
        md = "&#91;embedded content: one\\]\n\ntext\n\n&#91;embedded content: two\\]\n"
        html = fig("a1", "one") + fig("b2", "two")
        out = export(md, html, {"a1": w("a1"), "b2": w("b2")}).markdown
        self.assertEqual(out, "[one](widgets/a1.jsx)\n\ntext\n\n[two](widgets/b2.jsx)\n")

    def test_swapped_identical_captions_link_by_order(self) -> None:
        md = "&#91;embedded content: same\\]\n\n&#91;embedded content: same\\]\n"
        html = fig("a1", "same") + fig("b2", "same")
        out = export(md, html, {"a1": w("a1"), "b2": w("b2")}).markdown
        self.assertEqual(out, "[same](widgets/a1.jsx)\n\n[same](widgets/b2.jsx)\n")

    def test_same_node_twice_keeps_both_captions(self) -> None:
        md = "&#91;embedded content: one\\]\n\n&#91;embedded content: again\\]\n"
        bundle = export(md, fig("a1", "one") + fig("a1", "again"), {"a1": w("a1")})
        self.assertEqual(bundle.manifest["widgets"]["a1"]["captions"], ["one", "again"])
        self.assertEqual(len(bundle.widgets), 1)

    def test_caption_with_brackets_and_backslash(self) -> None:
        md = "&#91;embedded content: a \\[x\\] b\\\\c\\]\n"
        out = export(md, fig("n1", "a [x] b\\c"), {"n1": w("n1")}).markdown
        self.assertEqual(out, "[a \\[x\\] b\\\\c](widgets/n1.jsx)\n")

    def test_caption_cannot_inject_markdown(self) -> None:
        md = "&#91;embedded content: x\\]\n"
        html = fig("n1", "x&lt;img onerror=1&gt;*bold*")
        out = export(md.replace("x\\]", "x<img onerror=1>\\*bold\\*\\]"), html, {"n1": w("n1")}).markdown
        self.assertEqual(out, "[x\\<img onerror=1\\>\\*bold\\*](widgets/n1.jsx)\n")

    def test_placeholder_text_in_code_fence_is_left_alone(self) -> None:
        md = "```\n&#91;embedded content: fake\\]\n```\n\n&#91;embedded content: real\\]\n"
        out = export(md, fig("n1", "real"), {"n1": w("n1")}).markdown
        self.assertIn("&#91;embedded content: fake\\]", out)
        self.assertIn("[real](widgets/n1.jsx)", out)

    def test_mismatched_placeholders_fail_loudly(self) -> None:
        with self.assertRaises(PlaceholderMismatch):
            export("no placeholder here\n", HTML_ONE, {"n1": w("n1")})

    def test_caption_mismatch_fails_loudly(self) -> None:
        with self.assertRaises(PlaceholderMismatch):
            export("&#91;embedded content: other\\]\n", HTML_ONE, {"n1": w("n1")})

    def test_hostile_node_ids_are_refused(self) -> None:
        for bad in ("../../escape", "*", "a b", "a/b", ""):
            with self.subTest(bad=bad), self.assertRaises(InvalidNodeId):
                parse_embeds(fig(bad, "c"))

    def test_figure_without_caption_is_not_dropped(self) -> None:
        embeds = parse_embeds('<figure data-embed="node/n1"></figure>')
        self.assertEqual([(e.node_id, e.caption) for e in embeds], [("n1", "")])

    def test_parse_embeds_ignores_non_node_figures(self) -> None:
        page = "<figure><figcaption>plain</figcaption></figure>" + HTML_ONE
        self.assertEqual([e.node_id for e in parse_embeds(page)], ["n1"])

    def test_svg_snapshot_is_embedded_and_mapped(self) -> None:
        class Fake:
            def render(self, widget: Widget) -> str:
                return "<svg/>"

        bundle = export(MD_ONE, HTML_ONE, {"n1": w("n1", 2)}, Fake())
        self.assertEqual(bundle.markdown, "a\n\n[![arch & flow](widgets/n1.svg)](widgets/n1.jsx)\n")
        self.assertEqual(bundle.svgs, {"n1": "<svg/>"})
        self.assertEqual(bundle.manifest["widgets"]["n1"]["svg"], "widgets/n1.svg")

    def test_render_failure_fails_loudly(self) -> None:
        class Broken:
            def render(self, widget: Widget) -> str:
                raise RenderFailed(widget.node_id, "boom")

        with self.assertRaisesRegex(RenderFailed, "node/n1"):
            export(MD_ONE, HTML_ONE, {"n1": w("n1")}, Broken())


def make_snapshot(root: Path, widget_json: str | None = None, html: str = HTML_ONE) -> None:
    d = root / "d"
    (d / "widgets").mkdir(parents=True)
    for name, text in (("title.txt", "T"), ("export.md", MD_ONE), ("export.html", html)):
        (d / name).write_text(text, encoding="utf-8")
    if widget_json is not None:
        (d / "widgets" / "n1.json").write_text(widget_json, encoding="utf-8")


def run_cli(*argv: str) -> tuple[int, str]:
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        code = main(list(argv))
    return code, err.getvalue()


class SnapshotTests(unittest.TestCase):
    def test_real_export_round_trip_on_disk(self) -> None:
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(run_cli(str(FIXTURES), "scratch-motion", out)[0], 0)
            out_dir = Path(out)
            doc = (out_dir / "doc.md").read_text(encoding="utf-8")
            self.assertIn("[motion test · SMIL animate](widgets/b072e4a5-ef7e.jsx)", doc)
            self.assertNotIn("embedded content", doc)
            manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(
                manifest["widgets"]["b072e4a5-ef7e"],
                {"file": "widgets/b072e4a5-ef7e.jsx", "version": 1,
                 "captions": ["motion test · SMIL animate"]},
            )
            self.assertIn("useState", (out_dir / "widgets/b072e4a5-ef7e.jsx").read_text(encoding="utf-8"))

    def test_widget_is_read_only_from_its_own_doc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_snapshot(root)
            other = root / "other" / "widgets"
            other.mkdir(parents=True)
            (other / "n1.json").write_text('{"code":"X","pub":1}')
            with self.assertRaises(WidgetUnreadable):
                SnapshotSource(root).read_widget("d", "n1")

    def test_bad_widget_json_is_reported(self) -> None:
        for bad in ("{not json", '{"code":null,"pub":1}', '{"code":"x","pub":1.9}',
                    '{"code":"x","pub":true}', '{"code":"x"}'):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as tmp:
                make_snapshot(Path(tmp), bad)
                with self.assertRaises(WidgetUnreadable):
                    SnapshotSource(Path(tmp)).read_widget("d", "n1")

    def test_write_snapshot_round_trips_through_the_exporter(self) -> None:
        b64 = lambda text: base64.b64encode(text.encode()).decode()  # noqa: E731
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_snapshot(root, "d", "T", b64(MD_ONE), b64(HTML_ONE), {"n1": ("CODE", 4)})
            code, _ = run_cli(str(root), "d", str(root / "out"))
            manifest = json.loads((root / "out" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(manifest["widgets"]["n1"]["version"], 4)

    def test_write_snapshot_rejects_bad_base64(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(DocUnreadable):
            write_snapshot(Path(tmp), "d", "T", "!!", "!!", {})

    def test_missing_doc_is_an_export_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DocUnreadable):
                SnapshotSource(Path(tmp)).read_doc("nope")
            code, err = run_cli(tmp, "nope", str(Path(tmp, "out")))
        self.assertEqual(code, 1)
        self.assertIn("export failed: doc nope unreadable", err)

    def test_cli_reports_unreadable_widget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            make_snapshot(Path(tmp))
            code, err = run_cli(tmp, "d", str(Path(tmp, "out")))
        self.assertEqual(code, 1)
        self.assertIn("widget node/n1 unreadable", err)

    def test_hostile_node_id_writes_nothing_outside_out_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_snapshot(root, '{"code":"PWNED","pub":1}', fig("../../escape", "arch & flow"))
            (root / "escape.json").write_text('{"code":"PWNED","pub":1}')
            code, err = run_cli(str(root), "d", str(root / "o" / "out"))
            self.assertEqual(code, 1)
            self.assertIn("not [A-Za-z0-9_-]+", err)
            self.assertFalse(list(root.rglob("escape.jsx")))


@unittest.skipUnless(HAS_RENDERER, "run `npm install` in tools/ first")
class SvgTests(unittest.TestCase):
    TOOLS = ROOT.parent / "tools"

    def render(self, code: str) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp, "w.jsx"), Path(tmp, "w.svg")
            src.write_text(code, encoding="utf-8")
            done = subprocess.run(
                ["node", str(self.TOOLS / "render_svg.mjs"), str(src), str(dst)],
                capture_output=True, text=True,
            )
            done.stdout = dst.read_text(encoding="utf-8") if dst.exists() else ""
            return done

    def test_real_svg_render_is_well_formed(self) -> None:
        import xml.etree.ElementTree as ET

        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(run_cli("--svg", str(FIXTURES), "scratch-motion", out)[0], 0)
            svg = (Path(out) / "widgets/b072e4a5-ef7e.svg").read_text(encoding="utf-8")
            root = ET.fromstring(svg)
            self.assertTrue(root.tag.endswith("}svg"))
            self.assertIn("A dot moves across a line", svg)
            doc = (Path(out) / "doc.md").read_text(encoding="utf-8")
            self.assertIn("(widgets/b072e4a5-ef7e.svg)](widgets/b072e4a5-ef7e.jsx)", doc)

    def test_invalid_widget_code_surfaces_render_failed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            make_snapshot(Path(tmp), json.dumps({"code": "export default (", "pub": 1}))
            code, err = run_cli("--svg", tmp, "d", str(Path(tmp, "out")))
        self.assertEqual(code, 1)
        self.assertIn("could not be rendered to svg", err)

    def test_widget_cannot_write_files_or_spawn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp, "PWNED")
            for body in (
                f"process.getBuiltinModule('fs').writeFileSync('{target}','x')",
                f"process.getBuiltinModule('child_process').execSync('touch {target}')",
            ):
                done = self.render(f"export default()=>{{{body};return <svg/>}}")
                self.assertNotEqual(done.returncode, 0)
                self.assertFalse(target.exists())

    def test_widget_sees_empty_environment(self) -> None:
        done = self.render("export default()=><svg><text>{Object.keys(process.env).length}</text></svg>")
        self.assertIn("<text>0</text>", done.stdout)

    def test_output_is_sanitised_and_must_be_svg(self) -> None:
        done = self.render(
            "export default()=><svg><g dangerouslySetInnerHTML={{__html:"
            "'<script>x()</script><foreignObject><b/></foreignObject><rect onload=\"x()\" width=\"1\"/>'}}/></svg>"
        )
        self.assertEqual(done.returncode, 0)
        for banned in ("<script", "foreignObject", "onload"):
            self.assertNotIn(banned, done.stdout)
        self.assertIn("xmlns=", done.stdout)
        self.assertNotEqual(self.render("export default()=><div/>").returncode, 0)


if __name__ == "__main__":
    unittest.main()
