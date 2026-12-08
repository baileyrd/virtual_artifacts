"""The only door to the outside: where doc text and widget code come from."""
from __future__ import annotations

from typing import Protocol

from .model import Doc, Widget


class DocSource(Protocol):
    def read_doc(self, doc_id: str) -> Doc:
        """Markdown and HTML exports of the doc's tab; raise DocUnreadable on failure."""

    def read_widget(self, doc_id: str, node_id: str) -> Widget:
        """Widget code and version; raise WidgetUnreadable if it cannot be read.

        Read errors must surface as ExportError subclasses, never raw OSError.
        """


class SvgRenderer(Protocol):
    def render(self, widget: Widget) -> str:
        """First-frame SVG of the widget; raise RenderFailed if it cannot."""
