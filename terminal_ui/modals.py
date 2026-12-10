import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from textual import events, on, work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.markup import escape
from textual.screen import ModalScreen
from textual.timer import Timer
from textual.widgets import Input, Label, OptionList
from textual.widgets.option_list import Option
from tidalapi.media import Quality

from terminal_ui.utils import faced, trunc
from tidal_api.models import CachedTrack, SearchResults
from tidal_api.quality import AUDIO_QUALITIES

logger = logging.getLogger(__name__)

_SEARCH_MIN_CHARS = 2
_SEARCH_DEBOUNCE_SECONDS = 0.5
_SEARCH_HINT_INPUT = "Type to search  ·  ↓ or Enter: results  ·  Esc: close"
_SEARCH_HINT_LIST = "Enter: open  ·  ↑: edit search  ·  Esc: close"

_HELP: list[tuple[str, str | None]] = [
    ("Playback", None),
    ("SPACE", "Play / Pause"),
    ("N", "Next track"),
    ("P", "Previous track"),
    ("R", "Toggle shuffle"),
    ("U / D", "Volume +5% / -5%"),
    ("O", "Output device"),
    ("Q", "Audio quality"),
    ("Library", None),
    ("ENTER", "Select playlist / play"),
    ("S", "Toggle sort order"),
    ("CTRL+R", "Refresh library"),
    ("Navigation", None),
    ("L", "Focus sidebar"),
    ("A", "Focus artists"),
    ("B", "Focus albums"),
    ("T", "Focus table"),
    ("F / CTRL+S", "Search Tidal"),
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


class RefreshScreen(ModalScreen[None]):
    """Full-screen notice shown while a forced library refresh runs; the caller dismisses it."""

    @override
    def compose(self) -> ComposeResult:
        yield Label(
            faced(self.app, "Refreshing your library...", "(๑˃ᴗ˂)ﻭ"), id="loading-label"
        )


@dataclass
class SearchChoice:
    """A picked search result. `tracks` holds all track hits when `kind` is "track"."""

    kind: str
    id: int | str
    label: str
    tracks: list[CachedTrack]


class SearchScreen(ModalScreen[SearchChoice | None]):
    """Modal Tidal search: results appear while typing, the list picks on Enter."""

    def __init__(self, search: Callable[[str], SearchResults]) -> None:
        super().__init__()
        self._search = search
        self._results = SearchResults([], [], [], [])
        self._labels: dict[str, str] = {}
        self._debounce: Timer | None = None
        self._focus_results = False

    @override
    def compose(self) -> ComposeResult:
        with Vertical(id="search-dialog"):
            yield Input(placeholder="Search tracks, artists, albums, playlists")
            yield OptionList(id="search-list")

    def on_mount(self) -> None:
        dialog = self.query_one("#search-dialog")
        dialog.border_title = "Search"
        dialog.border_subtitle = _SEARCH_HINT_INPUT

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        """Tell the user which of the two boxes has the keyboard and how to reach the other."""
        in_list = event.widget is self.query_one("#search-list")
        self.query_one("#search-dialog").border_subtitle = (
            _SEARCH_HINT_LIST if in_list else _SEARCH_HINT_INPUT
        )

    @on(Input.Changed)
    def handle_typing(self, event: Input.Changed) -> None:
        if self._debounce:
            self._debounce.stop()
        query = event.value.strip()
        if len(query) >= _SEARCH_MIN_CHARS:
            self._debounce = self.set_timer(
                _SEARCH_DEBOUNCE_SECONDS, lambda: self._run_search(query)
            )

    def _first_option(self) -> int | None:
        menu = self.query_one("#search-list", OptionList)
        return next(
            (
                i
                for i in range(menu.option_count)
                if not menu.get_option_at_index(i).disabled
            ),
            None,
        )

    @on(OptionList.OptionHighlighted, "#search-list")
    def keep_header_visible(self, event: OptionList.OptionHighlighted) -> None:
        """A disabled section header cannot be highlighted, so scroll to it by hand."""
        if event.option_index == self._first_option():
            self.query_one("#search-list", OptionList).scroll_home(animate=False)

    def on_resize(self) -> None:
        """Keep the results list inside the dialog, or the highlight scrolls out of view."""
        # 5 rows: the input (3) plus the dialog border (2); the dialog caps at 80%.
        self.query_one("#search-list").styles.max_height = max(
            3, self.size.height * 80 // 100 - 5
        )

    @on(Input.Submitted)
    def handle_query(self, event: Input.Submitted) -> None:
        """Enter: search right away and move to the results."""
        if self._debounce:
            self._debounce.stop()
        query = event.value.strip()
        if query:
            self._focus_results = True
            self._run_search(query)

    @work(thread=True, exclusive=True)
    def _run_search(self, query: str) -> None:
        try:
            results = self._search(query)
        except Exception as e:
            logger.error(f"Search failed: {e}")
            return
        self.app.call_from_thread(self._show_results, results)

    def _show_results(self, results: SearchResults) -> None:
        self._results = results
        self._labels.clear()
        menu = self.query_one("#search-list", OptionList)
        menu.clear_options()
        # (title, kind, [(id, label used for the breadcrumb, text shown in the list)])
        sections: list[tuple[str, str, list[tuple[int | str, str, str]]]] = [
            (
                "Tracks",
                "track",
                [
                    (
                        t.id,
                        f"{t.artist_name} - {t.name}",
                        f"{t.artist_name} - {t.name}"
                        + (f"  ·  {t.album_name}" if t.album_name else "")
                        + (f" ({t.year})" if t.year else ""),
                    )
                    for t in results.tracks
                ],
            ),
            ("Artists", "artist", [(a.id, a.name, a.name) for a in results.artists]),
            (
                "Albums",
                "album",
                [
                    (
                        a.id,
                        f"{a.artist_name} - {a.name}",
                        f"{a.artist_name} - {a.name}"
                        + (f" ({a.year})" if a.year else ""),
                    )
                    for a in results.albums
                ],
            ),
            (
                "Playlists",
                "playlist",
                [(p.id, p.name, p.name) for p in results.playlists],
            ),
        ]
        for title, kind, items in sections:
            if not items:
                continue
            menu.add_option(Option(f"[b #88c0d0]{title}[/]", disabled=True))
            for item_id, label, shown in items:
                option_id = f"{kind}__{item_id}"
                self._labels[option_id] = label
                menu.add_option(Option(f" {escape(trunc(shown, 70))}", id=option_id))
        if not menu.option_count:
            menu.add_option(
                Option(faced(self.app, "No results", "(；︶；)"), disabled=True)
            )
        else:
            menu.action_first()
            if self._focus_results:
                menu.focus()
        self._focus_results = False

    @on(OptionList.OptionSelected, "#search-list")
    def handle_selection(self, event: OptionList.OptionSelected) -> None:
        kind, _, raw_id = str(event.option.id or "").partition("__")
        if not raw_id:
            return
        label = self._labels[str(event.option.id)]
        tracks = self._results.tracks if kind == "track" else []
        self.dismiss(SearchChoice(kind, raw_id, label, tracks))

    def on_key(self, event: events.Key) -> None:
        menu = self.query_one("#search-list", OptionList)
        if event.key == "escape":
            event.stop()
            self.dismiss(None)
        elif event.key == "down" and isinstance(self.focused, Input):
            if menu.option_count:
                event.stop()
                menu.focus()
                menu.action_first()
        elif (
            event.key == "up"
            and self.focused is menu
            and menu.highlighted in (None, self._first_option())
        ):
            event.stop()
            self.query_one(Input).focus()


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


class QualityScreen(ModalScreen[Quality | None]):
    """Modal for picking the streaming quality. Dismisses with a `Quality` or None."""

    def __init__(self, current: Quality) -> None:
        super().__init__()
        self._current = current

    @override
    def compose(self) -> ComposeResult:
        options = [
            Option(label, id=quality.name) for quality, label, _ in AUDIO_QUALITIES
        ]
        with Vertical(id="quality-dialog"):
            yield OptionList(*options, id="quality-list")

    def on_mount(self) -> None:
        self.query_one(
            "#quality-dialog"
        ).border_title = "Audio Quality  ·  Enter to select  ·  Esc to cancel"
        self.query_one("#quality-list", OptionList).highlighted = next(
            i for i, (q, _, _) in enumerate(AUDIO_QUALITIES) if q == self._current
        )

    @on(OptionList.OptionSelected, "#quality-list")
    def handle_selection(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(Quality[str(event.option.id)])

    def on_key(self, event: events.Key) -> None:
        if event.key == "escape":
            event.stop()
            self.dismiss(None)
