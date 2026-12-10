from typing import override

from textual import events, on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Label, OptionList
from textual.widgets.option_list import Option

_HELP: list[tuple[str, str | None]] = [
    ("Playback", None),
    ("SPACE", "Play / Pause"),
    ("N", "Next track"),
    ("P", "Previous track"),
    ("R", "Toggle shuffle"),
    ("← / →", "Seek -5s / +5s"),
    ("U / D", "Volume +5% / -5%"),
    ("O", "Output device"),
    ("Library", None),
    ("ENTER", "Select playlist / play"),
    ("S", "Toggle sort order"),
    ("Navigation", None),
    ("L", "Focus sidebar"),
    ("A", "Focus artists"),
    ("T", "Focus table"),
    ("CTRL+L", "Toggle sidebar"),
    ("?", "This help"),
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


_DEVICE_ID_PREFIX = "dev__"


class DeviceScreen(ModalScreen[str | None]):
    """Modal for picking an audio output device. Dismisses with device_id or None."""

    def __init__(self, devices: list[tuple[str, str]], current: str | None) -> None:
        super().__init__()
        self._devices = devices
        self._current = current or ""

    @override
    def compose(self) -> ComposeResult:
        options = [
            Option(label, id=f"{_DEVICE_ID_PREFIX}{dev_id}")
            for dev_id, label in self._devices
        ]
        with Vertical(id="device-dialog"):
            yield OptionList(*options, id="device-list")

    def on_mount(self) -> None:
        self.query_one(
            "#device-dialog"
        ).border_title = "Output Device  ·  Enter to select  ·  Esc to cancel"
        ol = self.query_one("#device-list", OptionList)
        for i, (dev_id, _) in enumerate(self._devices):
            if dev_id == self._current:
                ol.highlighted = i
                break

    @on(OptionList.OptionSelected, "#device-list")
    def handle_selection(self, event: OptionList.OptionSelected) -> None:
        raw_id = str(event.option.id or "")
        dev_id = raw_id[len(_DEVICE_ID_PREFIX) :]
        self.dismiss(dev_id)

    def on_key(self, event: events.Key) -> None:
        if event.key == "escape":
            event.stop()
            self.dismiss(None)
