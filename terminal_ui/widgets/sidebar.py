import logging
from typing import override

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.markup import escape
from textual.widgets import OptionList
from textual.widgets.option_list import Option, OptionDoesNotExist

from terminal_ui.utils import normalize_text
from tidal_api.models import CachedAlbum, CachedArtist, CachedPlaylist

logger = logging.getLogger(__name__)

_MAX_ENTRY = 46  # widest row in cells, branch prefix included; longer labels scroll
_MARQUEE_SECONDS = 0.4
_MARQUEE_GAP = "   "


class LibrarySidebar(Vertical):
    """Sidebar with three stacked sections: Library (playlists), Artists and Albums."""

    _content_width: int = 25

    def __init__(self, id: str | None = None) -> None:
        super().__init__(id=id)
        # menu id -> (option id, branch prefix, full label) per row
        self._rows: dict[str, list[tuple[str, str, str]]] = {}
        # menu id -> (marquee row index, scroll offset)
        self._marquee: dict[str, tuple[int, int]] = {}

    @override
    def compose(self) -> ComposeResult:
        with Vertical(id="library-section"):
            yield OptionList(id="library-menu")
        with Vertical(id="artists-section"):
            yield OptionList(id="artists-menu")
        with Vertical(id="albums-section"):
            yield OptionList(id="albums-menu")

    def on_mount(self) -> None:
        self.query_one("#library-section").border_title = "Library (L)"
        self.query_one("#artists-section").border_title = "Artists (A)"
        self.query_one("#albums-section").border_title = "Albums (B)"
        self.set_interval(_MARQUEE_SECONDS, self._tick_marquee)

    def _apply_width(self, entry_len: int) -> None:
        needed = entry_len + 4
        if needed > self._content_width:
            self._content_width = needed
            self.styles.width = self._content_width

    @staticmethod
    def _fit(prefix: str, label: str, offset: int | None = None) -> str:
        """Fit `prefix + label` into the entry width: ellipsis when static, a looping window at `offset`."""
        room = _MAX_ENTRY - len(prefix)
        if len(label) <= room:
            text = label
        elif offset is None:
            text = label[: room - 1] + "…"
        else:
            text = (label + _MARQUEE_GAP) * 2
            text = text[offset : offset + room]
        return escape(prefix + text)

    def _fill(self, menu_id: str, items: list[tuple[str, str]]) -> None:
        """Replace a menu's rows with `(option id, label)` pairs and widen the sidebar to fit."""
        menu = self.query_one(menu_id, OptionList)
        menu.clear_options()
        rows: list[tuple[str, str, str]] = []
        for i, (option_id, label) in enumerate(items):
            prefix = " └── " if i == len(items) - 1 else " ├── "
            label = normalize_text(label)
            rows.append((option_id, prefix, label))
            menu.add_option(Option(self._fit(prefix, label), id=option_id))
        self._rows[menu_id] = rows
        self._marquee.pop(menu_id, None)
        if rows:
            self._apply_width(
                max(min(len(p) + len(lb), _MAX_ENTRY) for _, p, lb in rows)
            )

    def _tick_marquee(self) -> None:
        """Scroll the highlighted row of each menu when its label does not fit."""
        for menu_id, rows in self._rows.items():
            menu = self.query_one(menu_id, OptionList)
            row = menu.highlighted
            last, offset = self._marquee.get(menu_id, (None, 0))
            if last is not None and last != row and last < len(rows):
                option_id, prefix, label = rows[last]
                menu.replace_option_prompt(option_id, self._fit(prefix, label))
            if row is None or row >= len(rows):
                self._marquee.pop(menu_id, None)
                continue
            option_id, prefix, label = rows[row]
            if len(label) <= _MAX_ENTRY - len(prefix):
                continue
            offset = (
                (offset + 1) % (len(label) + len(_MARQUEE_GAP)) if last == row else 0
            )
            self._marquee[menu_id] = (row, offset)
            menu.replace_option_prompt(option_id, self._fit(prefix, label, offset))

    def populate(self, playlists: list[CachedPlaylist]) -> None:
        self._fill(
            "#library-menu",
            [("fav", "My Favorites")] + [(f"pl_{p.id}", p.name) for p in playlists],
        )
        self.query_one("#library-menu", OptionList).highlighted = 0

    def populate_artists(self, artists: list[CachedArtist]) -> None:
        self._fill("#artists-menu", [(f"ar_{a.id}", a.name) for a in artists])

    def populate_albums(self, albums: list[CachedAlbum]) -> None:
        self._fill(
            "#albums-menu",
            [
                (
                    f"al_{a.id}",
                    f"{a.artist_name} - {a.name}" + (f" ({a.year})" if a.year else ""),
                )
                for a in albums
            ],
        )

    def set_unmarked(self, unmarked: bool) -> None:
        """Hide the row marks while the table shows a view the sidebar did not open (search)."""
        self.set_class(unmarked, "-unmarked")

    def focus_option(self, option_id: str) -> None:
        list_id = {
            "ar_": "#artists-menu",
            "al_": "#albums-menu",
        }.get(option_id[:3], "#library-menu")
        menu = self.query_one(list_id, OptionList)
        menu.focus()
        try:
            idx = menu.get_option_index(option_id)
            menu.highlighted = idx
        except OptionDoesNotExist:
            pass

    def toggle_visible(self) -> bool:
        """Toggle sidebar display. Returns the new visibility state."""
        self.display = not self.display
        return bool(self.display)
