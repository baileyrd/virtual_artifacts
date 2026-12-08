"""Plain data and errors. No I/O."""
from __future__ import annotations

from dataclasses import dataclass


class ExportError(Exception):
    """Base class: every export failure is loud and names what failed."""


class DocUnreadable(ExportError):
    def __init__(self, doc_id: str, reason: str) -> None:
        super().__init__(f"doc {doc_id} unreadable: {reason}")


class InvalidNodeId(ExportError):
    """A node ID from the export is not a safe file name; refuse rather than guess."""


class WidgetUnreadable(ExportError):
    def __init__(self, node_id: str, reason: str) -> None:
        super().__init__(f"widget node/{node_id} unreadable: {reason}")
        self.node_id = node_id


class RenderFailed(ExportError):
    def __init__(self, node_id: str, reason: str) -> None:
        super().__init__(f"widget node/{node_id} could not be rendered to svg: {reason}")
        self.node_id = node_id


class PlaceholderMismatch(ExportError):
    """Markdown placeholders and HTML embeds disagree, so widgets cannot be linked."""


@dataclass(frozen=True)
class Doc:
    """One tab as the Docs service exports it, in both formats."""

    title: str
    markdown: str
    html: str


@dataclass(frozen=True)
class Embed:
    """An embed block: which widget node, and its caption."""

    node_id: str
    caption: str


@dataclass(frozen=True)
class Widget:
    """A widget node: its module source and published version (`pub`)."""

    node_id: str
    code: str
    version: int

    @property
    def filename(self) -> str:
        return f"{self.node_id}.jsx"

    @property
    def svg_filename(self) -> str:
        return f"{self.node_id}.svg"


@dataclass(frozen=True)
class Bundle:
    """Everything the exporter writes: doc.md, widget files, manifest.json."""

    markdown: str
    widgets: tuple[Widget, ...]
    svgs: dict[str, str]  # node id -> first-frame snapshot, empty when not rendered
    manifest: dict[str, object]  # JSON-ready: doc_id, title, widgets{id: file, version, [svg], captions}
