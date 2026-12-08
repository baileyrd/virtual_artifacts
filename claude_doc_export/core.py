"""Pure parsing and rendering, plus one orchestrator that talks to a DocSource."""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser

from .model import Bundle, Doc, Embed, InvalidNodeId, PlaceholderMismatch, Widget, WidgetUnreadable
from .ports import DocSource, SvgRenderer

# Markdown export puts a widget on its own line as `&#91;embedded content: CAPTION\]`.
# Anchored to the line so brackets inside a caption cannot end the match early.
_PLACEHOLDER = re.compile(r"^(?:&#91;|\[)embedded content: (?P<caption>.*?)\\?\]$", re.MULTILINE)
_FENCE = re.compile(r"^(?P<mark>`{3,}|~{3,}).*?^(?P=mark)[ \t]*$", re.MULTILINE | re.DOTALL)
_MD_ESCAPE = re.compile(r"\\(.)")
_MD_SPECIAL = re.compile(r"([\\\[\]`*_<>])")
_NODE_ID = re.compile(r"[A-Za-z0-9_-]+")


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
            self._caption = []
        elif tag == "figcaption" and self._node_id is not None:
            self._in_caption = True

    def handle_data(self, data: str) -> None:
        if self._in_caption:
            self._caption.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "figcaption":
            self._in_caption = False
        elif tag == "figure" and self._node_id is not None:
            self.embeds.append(Embed(_safe_id(self._node_id), "".join(self._caption)))
            self._node_id = None


def _safe_id(node_id: str) -> str:
    if not _NODE_ID.fullmatch(node_id):
        raise InvalidNodeId(f"node id {node_id!r} is not [A-Za-z0-9_-]+")
    return node_id


def parse_embeds(page: str) -> tuple[Embed, ...]:
    parser = _EmbedParser()
    parser.feed(page)
    parser.close()
    return tuple(parser.embeds)


def _md_text(caption: str) -> str:
    """Markdown-side caption with its backslash escapes removed."""
    return _MD_ESCAPE.sub(r"\1", caption).strip()


def _placeholders(markdown: str) -> list[re.Match[str]]:
    fences = [m.span() for m in _FENCE.finditer(markdown)]
    return [
        m for m in _PLACEHOLDER.finditer(markdown)
        if not any(start <= m.start() < end for start, end in fences)
    ]


def weave(markdown: str, embeds: tuple[Embed, ...], svgs: frozenset[str] = frozenset()) -> str:
    """Replace each placeholder with its widget, matching in order.

    A widget with an svg snapshot becomes an image linking to the jsx master;
    otherwise a plain link to the jsx. Placeholder-like text inside code fences
    is left alone.
    """
    found = _placeholders(markdown)
    if len(found) != len(embeds):
        raise PlaceholderMismatch(
            f"{len(found)} placeholders in markdown, {len(embeds)} embeds in html"
        )
    for match, embed in zip(found, embeds):
        if _md_text(match["caption"]) != embed.caption.strip():
            raise PlaceholderMismatch(
                f"placeholder {match['caption']!r} does not match embed "
                f"node/{embed.node_id} caption {embed.caption!r}"
            )
    out, pos = [], 0
    for match, embed in zip(found, embeds):
        out += [markdown[pos:match.start()], _link(embed, svgs)]
        pos = match.end()
    out.append(markdown[pos:])
    return "".join(out)


def _link(embed: Embed, svgs: frozenset[str]) -> str:
    label, jsx = _label(embed.caption), f"widgets/{embed.node_id}.jsx"
    if embed.node_id in svgs:
        return f"[![{label}](widgets/{embed.node_id}.svg)]({jsx})"
    return f"[{label}]({jsx})"


def _label(caption: str) -> str:
    return _MD_SPECIAL.sub(r"\\\1", " ".join(caption.split()))


def build_bundle(
    doc_id: str, doc: Doc, widgets: tuple[Widget, ...], svgs: dict[str, str] | None = None
) -> Bundle:
    svgs = svgs or {}
    embeds = parse_embeds(doc.html)
    by_id = {w.node_id: w for w in widgets}
    entries: dict[str, dict[str, object]] = {}
    for e in embeds:
        widget = by_id.get(e.node_id)
        if widget is None:
            raise WidgetUnreadable(e.node_id, "not supplied to build_bundle")
        entry = entries.setdefault(e.node_id, {
            "file": f"widgets/{widget.filename}",
            "version": widget.version,
            **({"svg": f"widgets/{widget.svg_filename}"} if e.node_id in svgs else {}),
            "captions": [],
        })
        entry["captions"].append(e.caption)  # type: ignore[union-attr]
    manifest = {"doc_id": doc_id, "title": doc.title, "widgets": entries}
    return Bundle(weave(doc.markdown, embeds, frozenset(svgs)), widgets, svgs, manifest)


def export_doc(source: DocSource, doc_id: str, renderer: SvgRenderer | None = None) -> Bundle:
    """Read the doc and every widget it embeds; an unreadable or unrenderable widget aborts."""
    doc = source.read_doc(doc_id)
    ids = dict.fromkeys(e.node_id for e in parse_embeds(doc.html))
    widgets = tuple(source.read_widget(doc_id, node_id) for node_id in ids)
    svgs = {w.node_id: renderer.render(w) for w in widgets} if renderer else {}
    return build_bundle(doc_id, doc, widgets, svgs)
