from typing import override

from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Label


class HelpScreen(ModalScreen[None]):
    @override
    def compose(self) -> ComposeResult:
        with Vertical(id="help-dialog"):
            yield Label("COMMAND CENTER", classes="help-title")

            yield Label("Navigation", classes="help-section-title")
            with Horizontal(classes="help-row"):
                yield Label("?", classes="help-key")
                yield Label("Show this help view", classes="help-desc")
            with Horizontal(classes="help-row"):
                yield Label("L", classes="help-key")
                yield Label("Focus library sidebar", classes="help-desc")
            with Horizontal(classes="help-row"):
                yield Label("T", classes="help-key")
                yield Label("Focus tracks table", classes="help-desc")
            with Horizontal(classes="help-row"):
                yield Label("CTRL+L", classes="help-key")
                yield Label("Toggle sidebar visibility", classes="help-desc")

            yield Label("Actions", classes="help-section-title")
            with Horizontal(classes="help-row"):
                yield Label("ENTER", classes="help-key")
                yield Label("Select playlist / Play track", classes="help-desc")
            with Horizontal(classes="help-row"):
                yield Label("SPACE", classes="help-key")
                yield Label("Toggle Play/Pause", classes="help-desc")
            with Horizontal(classes="help-row"):
                yield Label("N", classes="help-key")
                yield Label("Play Next Track", classes="help-desc")
            with Horizontal(classes="help-row"):
                yield Label("P", classes="help-key")
                yield Label("Play Previous Track", classes="help-desc")
            with Horizontal(classes="help-row"):
                yield Label("S", classes="help-key")
                yield Label("Toggle sort (Newest/Oldest)", classes="help-desc")
            with Horizontal(classes="help-row"):
                yield Label("U", classes="help-key")
                yield Label("Volume Up (+5%)", classes="help-desc")
            with Horizontal(classes="help-row"):
                yield Label("D", classes="help-key")
                yield Label("Volume Down (-5%)", classes="help-desc")

            yield Label("Press any key to close", id="help-close-hint")

    def on_mount(self) -> None:
        self.query_one("#help-dialog").border_title = "Help & Controls"

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        self.dismiss()
