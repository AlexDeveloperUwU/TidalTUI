from typing import override

from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Label

# Each entry is either ("category", None) for a section header
# or ("KEY", "description") for a binding row.
_HELP: list[tuple[str, str | None]] = [
    ("Playback", None),
    ("SPACE",   "Play / Pause"),
    ("N",       "Next track"),
    ("P",       "Previous track"),
    ("A",       "Toggle shuffle"),
    ("U / D",   "Volume +5% / -5%"),

    ("Library", None),
    ("ENTER",   "Select playlist / play"),
    ("S",       "Toggle sort order"),

    ("Navigation", None),
    ("L",       "Focus sidebar"),
    ("T",       "Focus table"),
    ("CTRL+L",  "Toggle sidebar"),
    ("?",       "This help"),
]


class HelpScreen(ModalScreen[None]):
    @override
    def compose(self) -> ComposeResult:
        with Vertical(id="help-dialog"):
            for key, desc in _HELP:
                if desc is None:
                    yield Label(key, classes="help-category")
                else:
                    with Horizontal(classes="help-row"):
                        yield Label(key, classes="help-key")
                        yield Label(desc, classes="help-desc")

    def on_mount(self) -> None:
        self.query_one("#help-dialog").border_title = "Keybindings  ·  any key to close"

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        self.dismiss()
