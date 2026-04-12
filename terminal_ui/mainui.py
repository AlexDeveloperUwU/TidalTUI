import logging
from typing import Any, List, Optional

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.widgets import DataTable, Label, OptionList

from tidal_api.music import CachedPlaylist, CachedTrack, TidalDataProvider

logger = logging.getLogger(__name__)

# Column max widths (in characters) before truncating with ellipsis
_TRACK_TITLE_MAX = 36
_TRACK_ARTIST_MAX = 24
_PLAYLIST_NAME_MAX = 36


def trunc(text: str, max_len: int) -> str:
    """Truncate text to max_len, appending … if needed."""
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "…"


def format_duration(seconds: int) -> str:
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


class MainContainer(Container):
    BINDINGS = [
        Binding("s", "focus_sidebar", "Sidebar", show=True),
        Binding("t", "focus_table", "Table", show=True),
        Binding("b", "go_back", "Back", show=True),
        Binding("o", "toggle_sort", "Sort ↕", show=True),
    ]

    def __init__(self, data_provider: TidalDataProvider, **kwargs: Any):
        super().__init__(**kwargs)
        self.data_provider = data_provider
        self.current_view = "none"
        self.active_menu_selection = "none"
        self.current_playlist_id: Optional[str] = None
        self.newest_first: bool = True

    def compose(self) -> ComposeResult:
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Label("Library", classes="section-title")
                yield OptionList("My Favorites", "My Playlists", id="library-menu")
            with Vertical(id="content-area"):
                yield DataTable(id="main-table")

    def on_mount(self) -> None:
        table = self.query_one("#main-table", DataTable)
        table.cursor_type = "row"
        table.zebra_stripes = False
        self.query_one("#library-menu").focus()
        # Warm all caches silently in the background
        self.refresh_cache_background()

    @work(thread=True)
    def refresh_cache_background(self) -> None:
        try:
            self.data_provider.refresh_all_caches()
        except Exception as e:
            logger.warning(f"Background cache refresh failed: {e}")

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_focus_sidebar(self) -> None:
        self.query_one("#library-menu").focus()

    def action_focus_table(self) -> None:
        self.query_one("#main-table").focus()

    def action_go_back(self) -> None:
        if (
            self.current_view == "tracks"
            and self.active_menu_selection == "My Playlists"
        ):
            self.load_playlists()
            self.action_focus_table()
        else:
            self.action_focus_sidebar()

    def action_toggle_sort(self) -> None:
        self.newest_first = not self.newest_first
        label = "Newest first" if self.newest_first else "Oldest first"
        self.app.notify(f"Sort: {label}")

        if self.current_view == "tracks":
            if self.active_menu_selection == "My Favorites":
                self.load_favorites()
            elif (
                self.active_menu_selection == "My Playlists"
                and self.current_playlist_id
            ):
                self.load_playlist_tracks(self.current_playlist_id)
        elif self.current_view == "playlists":
            self.load_playlists()

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    @on(OptionList.OptionSelected, "#library-menu")
    def handle_menu_selection(self, event: OptionList.OptionSelected) -> None:
        selection = str(event.option.prompt)
        self.active_menu_selection = selection
        if selection == "My Favorites":
            self.load_favorites()
        elif selection == "My Playlists":
            self.load_playlists()

    @on(DataTable.RowSelected, "#main-table")
    def handle_row_selection(self, event: DataTable.RowSelected) -> None:
        row_key = str(event.row_key.value)
        if self.current_view == "playlists":
            self.current_playlist_id = row_key
            self.load_playlist_tracks(row_key)
        elif self.current_view == "tracks":
            logger.info(f"Track selected for playback: {row_key}")

    # ------------------------------------------------------------------
    # Data loaders (background threads)
    # ------------------------------------------------------------------

    @work(thread=True)
    def load_favorites(self) -> None:
        try:
            tracks = self.data_provider.get_favorite_tracks(
                newest_first=self.newest_first
            )
            self.app.call_from_thread(self.populate_tracks_table, tracks)
        except Exception as e:
            logger.error(f"Error loading favorites: {e}")

    @work(thread=True)
    def load_playlists(self) -> None:
        try:
            playlists = self.data_provider.get_user_playlists(
                newest_first=self.newest_first
            )
            self.app.call_from_thread(self.populate_playlists_table, playlists)
        except Exception as e:
            logger.error(f"Error loading playlists: {e}")

    @work(thread=True)
    def load_playlist_tracks(self, playlist_id: str) -> None:
        self.current_playlist_id = playlist_id
        try:
            tracks = self.data_provider.get_playlist_tracks(
                playlist_id, newest_first=self.newest_first
            )
            self.app.call_from_thread(self.populate_tracks_table, tracks)
        except Exception as e:
            logger.error(f"Error loading playlist tracks: {e}")

    # ------------------------------------------------------------------
    # Table population
    # ------------------------------------------------------------------

    def populate_tracks_table(self, tracks: List[CachedTrack]) -> None:
        self.current_view = "tracks"
        table = self.query_one("#main-table", DataTable)
        table.clear(columns=True)
        table.add_columns("Title", "Artist", "Duration")
        for track in tracks:
            table.add_row(
                trunc(track.name, _TRACK_TITLE_MAX),
                trunc(track.artist_name, _TRACK_ARTIST_MAX),
                format_duration(track.duration),
                key=str(track.id),
            )
        table.focus()

    def populate_playlists_table(self, playlists: List[CachedPlaylist]) -> None:
        self.current_view = "playlists"
        table = self.query_one("#main-table", DataTable)
        table.clear(columns=True)
        table.add_columns("Name", "Tracks", "Duration")
        for pl in playlists:
            table.add_row(
                trunc(pl.name, _PLAYLIST_NAME_MAX),
                str(pl.num_tracks),
                format_duration(pl.duration),
                key=str(pl.id),
            )
        table.focus()
