"""The only door to the outside: where doc text and widget code come from."""
from __future__ import annotations

from typing import Protocol

from .model import Doc, Widget


class DocSource(Protocol):
    def read_doc(self, doc_id: str) -> Doc:
        """Markdown and HTML exports of the doc's tab."""

    def read_widget(self, node_id: str) -> Widget:
        """Widget code and version; raise WidgetUnreadable if it cannot be read."""


class SvgRenderer(Protocol):
    def render(self, widget: Widget) -> str:
        """First-frame SVG of the widget; raise RenderFailed if it cannot."""
