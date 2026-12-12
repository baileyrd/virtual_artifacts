"""Render the roadmap view from synthetic data: python -m vmd.example"""
from pathlib import Path

from .core import Store
from .sources import CapturedSource

FIX = Path(__file__).parent / "fixtures"
VIEW = {
    "template": "# {{project}} roadmap\n\n## Cards\n{% each cards %}- [{{lane}}] #{{number}} {{title}} ({{column}})\n{% end %}\n## Decisions\n{% each decisions %}- {{date}}: {{text}}\n{% end %}",
    "vars": {"project": "virtualized_markdown"},
    "queries": {
        "cards": {"source": "mill_board", "op": "roadmap"},
        "decisions": {"source": "remind_me", "op": "decisions"},
    },
}


def build() -> Store:
    store = Store()
    store.put_view("docs/roadmap.md", VIEW)
    store.snapshot(CapturedSource.from_files("mill_board", {"roadmap": FIX / "synthetic_roadmap.json"}), "roadmap", {})
    store.snapshot(CapturedSource.from_files("remind_me", {"decisions": FIX / "synthetic_decisions.json"}), "decisions", {})
    return store


if __name__ == "__main__":
    print(build().open("docs/roadmap.md"))
