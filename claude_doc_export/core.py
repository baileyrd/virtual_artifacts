"""Pure parsing and rendering, plus one orchestrator that talks to a DocSource."""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser

from .model import Bundle, Doc, Embed, PlaceholderMismatch, Widget
from .ports import DocSource, SvgRenderer

# Markdown export replaces a widget with e.g. `&#91;embedded content: CAPTION\]`.
_PLACEHOLDER = re.compile(r"(?:&#91;|\[)embedded content: (?P<caption>.*?)\\?\]")
_MD_ESCAPE = re.compile(r"\\(.)")


class _EmbedParser(HTMLParser):
    """Collects `<figure data-embed="node/ID"><figcaption>…` in document order."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.embeds: list[Embed] = []
        self._node_id: str | None = None
        self._in_caption = False
        self._caption: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "figure":
            ref = dict(attrs).get("data-embed") or ""
            self._node_id = ref.removeprefix("node/") if ref.startswith("node/") else None
        elif tag == "figcaption" and self._node_id:
            self._in_caption, self._caption = True, []

    def handle_data(self, data: str) -> None:
        if self._in_caption:
            self._caption.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "figcaption" and self._in_caption and self._node_id:
            self.embeds.append(Embed(self._node_id, "".join(self._caption)))
            self._in_caption = False
        elif tag == "figure":
            self._node_id = None


def parse_embeds(page: str) -> tuple[Embed, ...]:
    parser = _EmbedParser()
    parser.feed(page)
    return tuple(parser.embeds)


def _norm(caption: str) -> str:
    return _MD_ESCAPE.sub(r"\1", html.unescape(caption)).strip()


def weave(markdown: str, embeds: tuple[Embed, ...], svgs: frozenset[str] = frozenset()) -> str:
    """Replace each placeholder with its widget, matching in order.

    A widget with an svg snapshot becomes an image linking to the jsx master;
    otherwise a plain link to the jsx.
    """
    found = list(_PLACEHOLDER.finditer(markdown))
    if len(found) != len(embeds):
        raise PlaceholderMismatch(
            f"{len(found)} placeholders in markdown, {len(embeds)} embeds in html"
        )
    for match, embed in zip(found, embeds):
        if _norm(match["caption"]) != _norm(embed.caption):
            raise PlaceholderMismatch(
                f"placeholder {match['caption']!r} does not match embed "
                f"node/{embed.node_id} caption {embed.caption!r}"
            )
    links = iter(embeds)
    return _PLACEHOLDER.sub(
        lambda m: _link(next(links), svgs), markdown
    )


def _link(embed: Embed, svgs: frozenset[str]) -> str:
    label, jsx = _label(embed.caption), f"widgets/{embed.node_id}.jsx"
    if embed.node_id in svgs:
        return f"[![{label}](widgets/{embed.node_id}.svg)]({jsx})"
    return f"[{label}]({jsx})"


def _label(caption: str) -> str:
    return caption.replace("[", "(").replace("]", ")")


def build_bundle(
    doc_id: str, doc: Doc, widgets: tuple[Widget, ...], svgs: dict[str, str] | None = None
) -> Bundle:
    svgs = svgs or {}
    embeds = parse_embeds(doc.html)
    by_id = {w.node_id: w for w in widgets}
    manifest = {
        "doc_id": doc_id,
        "title": doc.title,
        "widgets": {
            e.node_id: {
                "file": f"widgets/{by_id[e.node_id].filename}",
                "version": by_id[e.node_id].version,
                **({"svg": f"widgets/{by_id[e.node_id].svg_filename}"} if e.node_id in svgs else {}),
                "caption": e.caption,
            }
            for e in embeds
        },
    }
    return Bundle(weave(doc.markdown, embeds, frozenset(svgs)), widgets, svgs, manifest)


def export_doc(source: DocSource, doc_id: str, renderer: SvgRenderer | None = None) -> Bundle:
    """Read the doc and every widget it embeds; an unreadable or unrenderable widget aborts."""
    doc = source.read_doc(doc_id)
    ids = dict.fromkeys(e.node_id for e in parse_embeds(doc.html))
    widgets = tuple(source.read_widget(node_id) for node_id in ids)
    svgs = {w.node_id: renderer.render(w) for w in widgets} if renderer else {}
    return build_bundle(doc_id, doc, widgets, svgs)
