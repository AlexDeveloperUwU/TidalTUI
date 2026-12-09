import logging
from typing import override

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.markup import escape
from textual.widgets import OptionList
from textual.widgets.option_list import Option, OptionDoesNotExist

from terminal_ui.utils import trunc
from tidal_api.models import CachedArtist, CachedPlaylist

logger = logging.getLogger(__name__)


class LibrarySidebar(Vertical):
    """Sidebar with two stacked sections: Library (playlists) and Artists."""

    _content_width: int = 25

    @override
    def compose(self) -> ComposeResult:
        with Vertical(id="library-section"):
            yield OptionList(id="library-menu")
        with Vertical(id="artists-section"):
            yield OptionList(id="artists-menu")

    def on_mount(self) -> None:
        self.query_one("#library-section").border_title = "Library"
        self.query_one("#artists-section").border_title = "Artists"

    def _apply_width(self, entry_len: int) -> None:
        needed = entry_len + 4
        if needed > self._content_width:
            self._content_width = needed
            self.styles.width = self._content_width

    def populate(self, playlists: list[CachedPlaylist]) -> None:
        menu = self.query_one("#library-menu", OptionList)
        menu.clear_options()

        menu.add_option(Option(" ├── My Favorites", id="fav"))
        menu.highlighted = 0

        max_len = len(" ├── My Favorites")
        for i, pl in enumerate(playlists):
            clean_name = trunc(pl.name, 60)
            prefix = " └── " if i == len(playlists) - 1 else " ├── "
            full_str = f"{prefix}{clean_name}"
            max_len = max(max_len, len(full_str))
            menu.add_option(Option(escape(full_str), id=f"pl_{pl.id}"))

        self._apply_width(max_len)

    def populate_artists(self, artists: list[CachedArtist]) -> None:
        menu = self.query_one("#artists-menu", OptionList)
        menu.clear_options()

        max_len = 0
        for i, artist in enumerate(artists):
            clean_name = trunc(artist.name, 60)
            prefix = " └── " if i == len(artists) - 1 else " ├── "
            full_str = f"{prefix}{clean_name}"
            max_len = max(max_len, len(full_str))
            menu.add_option(Option(escape(full_str), id=f"ar_{artist.id}"))

        if max_len:
            self._apply_width(max_len)

    def focus_option(self, option_id: str) -> None:
        list_id = "#artists-menu" if option_id.startswith("ar_") else "#library-menu"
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
