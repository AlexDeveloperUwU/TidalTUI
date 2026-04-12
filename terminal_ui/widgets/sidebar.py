import logging
from typing import override

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.markup import escape
from textual.widgets import OptionList
from textual.widgets.option_list import Option, OptionDoesNotExist

from tidal_api.models import CachedPlaylist
from terminal_ui.utils import trunc

logger = logging.getLogger(__name__)


class LibrarySidebar(Vertical):
    """Dumb display widget: renders the OptionList and exposes populate/focus/toggle."""

    @override
    def compose(self) -> ComposeResult:
        yield OptionList(id="library-menu")

    def on_mount(self) -> None:
        self.border_title = "Library"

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

        self.styles.width = max_len + 4

    def focus_option(self, option_id: str) -> None:
        menu = self.query_one("#library-menu", OptionList)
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
