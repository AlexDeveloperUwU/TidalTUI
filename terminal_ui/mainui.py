import logging
import unicodedata
from typing import Any, ClassVar, Protocol, cast, override

from textual import events, on, work
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Container, Horizontal, Vertical
from textual.css.query import NoMatches
from textual.markup import escape
from textual.screen import ModalScreen
from textual.widgets import DataTable, Label, OptionList
from textual.widgets.option_list import Option, OptionDoesNotExist

from audio_api.player import PlayerState, TidalPlayer
from tidal_api.music import CachedPlaylist, CachedTrack, TidalDataProvider

logger = logging.getLogger(__name__)

_TRACK_TITLE_MAX = 35
_TRACK_ARTIST_MAX = 28


class AppWithExtended(Protocol):
    player: TidalPlayer

    def show_status(self, text: str, is_error: bool = False) -> None: ...


def normalize_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def trunc(text: str, max_len: int) -> str:
    text = normalize_text(text)
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def format_duration(seconds: int) -> str:
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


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

            yield Label("Press any key to close", id="help-close-hint")

    def on_mount(self) -> None:
        self.query_one("#help-dialog").border_title = "Help & Controls"

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        self.dismiss()


class MainContainer(Container):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+l", "toggle_sidebar", "Sidebar Toggle"),
        Binding("l", "focus_sidebar", "Focus Library"),
        Binding("t", "focus_table", "Focus Table"),
        Binding("s", "toggle_sort", "Sort"),
        Binding("space", "toggle_playback", "Play/Pause"),
        Binding("n", "next_track", "Next"),
        Binding("p", "prev_track", "Prev"),
        Binding("?", "show_help", "Help"),
    ]

    data_provider: TidalDataProvider
    active_menu_selection: str
    current_playlist_id: str | None
    newest_first: bool

    loaded_tracks: list[CachedTrack]
    playing_tracks: list[CachedTrack]
    playing_index: int

    def __init__(self, data_provider: TidalDataProvider, id: str | None = None) -> None:
        super().__init__(id=id)
        self.data_provider = data_provider
        self.active_menu_selection = "fav"
        self.current_playlist_id = None
        self.newest_first = True

        self.loaded_tracks = []
        self.playing_tracks = []
        self.playing_index = -1
        self._title_col_key: Any = None

    def _get_playing_track_id(self) -> int | None:
        if self.playing_tracks and 0 <= self.playing_index < len(self.playing_tracks):
            return self.playing_tracks[self.playing_index].id
        return None

    @property
    def _app(self) -> AppWithExtended:
        return cast(AppWithExtended, cast(object, self.app))

    def _render_shortcuts(self, width: int = 120) -> str:
        if width < 115:
            return escape("[?]")
        return escape("[?] Help")

    @override
    def compose(self) -> ComposeResult:
        with Vertical(id="main-ui-wrapper"):
            with Horizontal(id="center-area"):
                with Vertical(id="sidebar-wrapper"):
                    yield OptionList(id="library-menu")
                with Vertical(id="table-wrapper"):
                    yield DataTable(id="main-table")

            with Horizontal(id="footer-box"):
                yield Label("Choose a track to play", id="player-info")
                with Horizontal(id="footer-right"):
                    yield Label(
                        self._render_shortcuts(),
                        id="shortcuts-text",
                    )
                    yield Label("", id="status-text")

    def on_mount(self) -> None:
        self.query_one("#sidebar-wrapper").border_title = "Library"
        table_wrapper = self.query_one("#table-wrapper")
        table_wrapper.border_title = "[#b48ead]Tidal TUI[/] > [#81a1c1]My Favorites[/]"

        table = self.query_one("#main-table", DataTable)
        table.cursor_type = "row"
        table.zebra_stripes = False
        table.show_horizontal_lines = True  # type: ignore[attr-defined]

        self.query_one("#library-menu").focus()

        if self.data_provider.playlists_cached:
            self.populate_sidebar(
                self.data_provider.get_user_playlists(self.newest_first)
            )
            if (
                self.active_menu_selection == "fav"
                and self.data_provider.favorites_cached
            ):
                self.populate_tracks_table(
                    self.data_provider.get_favorite_tracks(self.newest_first)
                )

        self._update_responsive_ui()
        self.refresh_cache_and_sidebar()
        self.set_interval(0.5, self.update_player_info)
        self._app.show_status("Syncing library...")

    def on_resize(self, event: events.Resize) -> None:
        self._update_responsive_ui(event.size.width)

    def _update_responsive_ui(self, width: int | None = None) -> None:
        if width is None:
            app_size = getattr(self.app, "size", None)
            width = int(app_size.width) if app_size else 120

        try:
            shortcuts_label = self.query_one("#shortcuts-text", Label)
            shortcuts_label.update(self._render_shortcuts(width=width))
        except NoMatches:
            pass  # widget not yet mounted
        self.update_player_info()

    def update_player_info(self) -> None:
        try:
            info = self.query_one("#player-info", Label)
        except NoMatches:
            return

        player = self._app.player

        if not player.current_track_name:
            info.update("Play something! (＾▽＾)")
            return

        width = getattr(self.app, "size", None)
        term_width = width.width if width else 120
        max_title_len = 35 if term_width >= 110 else 20
        safe_name = escape(trunc(player.current_track_name, max_title_len))

        if player.state == PlayerState.BUFFERING:
            info.update(
                f"[#ebcb8b][...][/] [#eceff4]{safe_name}[/]  [#88c0d0]Buffering track...[/]"
            )
            return

        status_icon = ">" if player.state == PlayerState.PLAYING else "||"

        progress = 0.0
        if player.duration > 0:
            progress = min(1.0, player.current_time / player.duration)

        bar_len = 25
        filled = int(progress * bar_len)

        bar_filled = "=" * filled
        bar_empty = "-" * (bar_len - filled)
        bar_visual = f"[#88c0d0][{bar_filled}{bar_empty}][/]"

        cur_str = format_duration(int(player.current_time))
        dur_str = format_duration(int(player.duration))

        info.update(
            f"[#ebcb8b]{status_icon}[/] [#eceff4]{safe_name}[/]  {bar_visual}  [#8fbcbb]{cur_str}[/] / [#8fbcbb]{dur_str}[/]"
        )

    @work(thread=True)
    def refresh_cache_and_sidebar(self) -> None:
        try:
            self.data_provider.refresh_core_library()
            playlists = self.data_provider.get_user_playlists(
                newest_first=self.newest_first
            )
            self.app.call_from_thread(self.populate_sidebar, playlists)

            if self.active_menu_selection == "fav":
                self.load_favorites()
            elif self.active_menu_selection == "playlist" and self.current_playlist_id:
                self.load_playlist_tracks(self.current_playlist_id)

            self.data_provider.refresh_all_playlist_tracks()
        except Exception as e:
            logger.warning(f"Background cache refresh failed: {e}")

    def populate_sidebar(self, playlists: list[CachedPlaylist]) -> None:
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

        sidebar = self.query_one("#sidebar-wrapper")
        sidebar.styles.width = max_len + 4
        self._app.show_status("Ready.")

    def action_toggle_sidebar(self) -> None:
        sidebar = self.query_one("#sidebar-wrapper")
        sidebar.display = not sidebar.display
        if not sidebar.display:
            self.query_one("#main-table").focus()

    def action_focus_sidebar(self) -> None:
        menu = self.query_one("#library-menu", OptionList)
        menu.focus()
        target_id = (
            "fav"
            if self.active_menu_selection == "fav"
            else f"pl_{self.current_playlist_id}"
        )
        try:
            idx = menu.get_option_index(target_id)
            menu.highlighted = idx
        except OptionDoesNotExist:
            pass

    def action_focus_table(self) -> None:
        self.query_one("#main-table").focus()

    def action_show_help(self) -> None:
        self.app.push_screen(HelpScreen())

    def action_toggle_playback(self) -> None:
        player = self._app.player

        if not player.current_track_name and self.loaded_tracks:
            try:
                table = self.query_one("#main-table", DataTable)
                row_idx = table.cursor_coordinate.row
                if 0 <= row_idx < len(self.loaded_tracks):
                    track = self.loaded_tracks[row_idx]
                    self.playing_tracks = self.loaded_tracks
                    self.playing_index = row_idx
                    self._start_playback(
                        track.id, trunc(track.name, _TRACK_TITLE_MAX), track.duration
                    )
                    return
            except Exception as e:
                logger.error(f"Could not initiate playback from selection: {e}")

        player.toggle_playback()

    def _update_table_cursor(self) -> None:
        try:
            table = self.query_one("#main-table", DataTable)
            table.move_cursor(row=self.playing_index)
        except NoMatches:
            pass

    def action_next_track(self) -> None:
        if (
            self.playing_tracks
            and self.playing_index >= 0
            and self.playing_index < len(self.playing_tracks) - 1
        ):
            self.playing_index += 1
            track = self.playing_tracks[self.playing_index]
            self._start_playback(
                track.id, trunc(track.name, _TRACK_TITLE_MAX), track.duration
            )
            self._update_table_cursor()

    def action_prev_track(self) -> None:
        if self.playing_tracks and self.playing_index > 0:
            self.playing_index -= 1
            track = self.playing_tracks[self.playing_index]
            self._start_playback(
                track.id, trunc(track.name, _TRACK_TITLE_MAX), track.duration
            )
            self._update_table_cursor()

    def action_toggle_sort(self) -> None:
        self.newest_first = not self.newest_first
        label = "Newest first" if self.newest_first else "Oldest first"
        self._app.show_status(f"Sort: {label}")

        if self.active_menu_selection == "fav":
            self.load_favorites()
        elif self.active_menu_selection == "playlist" and self.current_playlist_id:
            self.load_playlist_tracks(self.current_playlist_id)

    @on(OptionList.OptionSelected, "#library-menu")
    def handle_menu_selection(self, event: OptionList.OptionSelected) -> None:
        if not event.option.id:
            return

        option_id = str(event.option.id)
        if option_id == "fav":
            self.active_menu_selection = "fav"
            self.current_playlist_id = None
            self.query_one(
                "#table-wrapper"
            ).border_title = "[#b48ead]Tidal TUI[/] > [#81a1c1]My Favorites[/]"
            self.load_favorites()
        elif option_id.startswith("pl_"):
            self.active_menu_selection = "playlist"
            self.current_playlist_id = option_id[3:]

            pl_name = "Playlist"
            if self.data_provider.playlists_cached:
                for pl in self.data_provider.get_user_playlists(newest_first=False):
                    if pl.id == self.current_playlist_id:
                        pl_name = pl.name
                        break

            clean_breadcrumb = escape(normalize_text(pl_name))
            self.query_one(
                "#table-wrapper"
            ).border_title = f"[#b48ead]Tidal TUI[/] > [#81a1c1]{clean_breadcrumb}[/]"
            self.load_playlist_tracks(self.current_playlist_id)

        self.query_one("#main-table").focus()

    @on(DataTable.RowSelected, "#main-table")
    def handle_row_selection(self, event: DataTable.RowSelected) -> None:
        row_key = str(event.row_key.value)
        track_id = int(row_key)

        self.playing_tracks = self.loaded_tracks
        for i, track in enumerate(self.playing_tracks):
            if track.id == track_id:
                self.playing_index = i
                break

        track = self.data_provider.get_cached_track(track_id)
        if track:
            self._start_playback(
                track_id, trunc(track.name, _TRACK_TITLE_MAX), track.duration
            )
        else:
            self._app.show_status("Track info not found.", True)

    @work(thread=True)
    def _start_playback(self, track_id: int, name: str, duration: int) -> None:
        self.app.call_from_thread(self._app.show_status, "Acquiring Stream...")

        url = self.data_provider.get_track_stream_url(track_id)
        if url:
            self._app.player.play_track(url, name, duration)
            self.app.call_from_thread(self._refresh_playing_marker)
            self.app.call_from_thread(self._app.show_status, "Playback Initialized.")
        else:
            self.app.call_from_thread(
                self._app.show_status, "Failed to get stream URL.", True
            )

    @work(thread=True)
    def load_favorites(self) -> None:
        self.app.call_from_thread(self._set_table_loading, True)
        try:
            tracks = self.data_provider.get_favorite_tracks(
                newest_first=self.newest_first
            )
            self.loaded_tracks = tracks
            self.app.call_from_thread(self.populate_tracks_table, tracks)
        except Exception as e:
            logger.error(f"Error loading favorites: {e}")
        finally:
            self.app.call_from_thread(self._set_table_loading, False)

    @work(thread=True)
    def load_playlist_tracks(self, playlist_id: str) -> None:
        self.app.call_from_thread(self._set_table_loading, True)
        try:
            tracks = self.data_provider.get_playlist_tracks(
                playlist_id, newest_first=self.newest_first
            )
            self.loaded_tracks = tracks
            self.app.call_from_thread(self.populate_tracks_table, tracks)
        except Exception as e:
            logger.error(f"Error loading playlist tracks: {e}")
        finally:
            self.app.call_from_thread(self._set_table_loading, False)

    def _set_table_loading(self, loading: bool) -> None:
        try:
            table = self.query_one("#main-table", DataTable)
            table.loading = loading
        except NoMatches:
            pass

    def _scroll_to_playing_row(self, table: DataTable[Any], row: int) -> None:
        """Move cursor to row and center it in the viewport."""
        # scroll=False prevents DataTable's default "just make it visible" scroll
        # so it doesn't fight with our centering scroll below.
        table.move_cursor(row=row, scroll=False)

        def do_center() -> None:
            try:
                region = table._get_row_region(row)  # type: ignore[attr-defined]
                table.scroll_to_region(region, animate=True, center=True)
            except Exception:
                pass

        # Defer until after the next layout pass so region coordinates are accurate.
        # This matters when the table was just populated and hasn't been laid out yet.
        table.call_after_refresh(do_center)

    def populate_tracks_table(self, tracks: list[CachedTrack]) -> None:
        playing_id = self._get_playing_track_id()
        table = self.query_one("#main-table", DataTable)
        table.clear(columns=True)
        self._title_col_key, *_ = table.add_columns("Title", "Artist", "Duration")
        playing_row: int | None = None
        for i, track in enumerate(tracks):
            is_playing = track.id == playing_id
            prefix = "▶ " if is_playing else "  "
            table.add_row(
                escape(prefix + trunc(track.name, _TRACK_TITLE_MAX)),
                escape(trunc(track.artist_name, _TRACK_ARTIST_MAX)),
                format_duration(track.duration),
                key=str(track.id),
            )
            if is_playing:
                playing_row = i

        if tracks:
            try:
                if playing_row is not None:
                    self._scroll_to_playing_row(table, playing_row)
                else:
                    table.move_cursor(row=0)
            except Exception as e:
                logger.warning(f"Could not pre-select table cursor: {e}")

    def _refresh_playing_marker(self) -> None:
        if self._title_col_key is None:
            return
        playing_id = self._get_playing_track_id()
        try:
            table = self.query_one("#main-table", DataTable)
            playing_row: int | None = None
            for i, track in enumerate(self.loaded_tracks):
                is_playing = track.id == playing_id
                prefix = "▶ " if is_playing else "  "
                try:
                    table.update_cell(
                        str(track.id),
                        self._title_col_key,
                        escape(prefix + trunc(track.name, _TRACK_TITLE_MAX)),
                    )
                except Exception:
                    pass
                if is_playing:
                    playing_row = i
            if playing_row is not None:
                self._scroll_to_playing_row(table, playing_row)
        except NoMatches:
            pass
