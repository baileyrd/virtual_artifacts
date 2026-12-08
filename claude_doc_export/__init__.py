"""Export a Claude Doc to doc.md plus one file per widget and a manifest."""
from .core import build_bundle, export_doc, parse_embeds, weave
from .model import Bundle, Doc, Embed, ExportError, PlaceholderMismatch, RenderFailed, Widget, WidgetUnreadable
from .ports import DocSource, SvgRenderer

__all__ = [
    "Bundle", "Doc", "DocSource", "Embed", "ExportError", "PlaceholderMismatch", "RenderFailed", "SvgRenderer",
    "Widget", "WidgetUnreadable", "build_bundle", "export_doc", "parse_embeds", "weave",
]
