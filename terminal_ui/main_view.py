import logging
from pathlib import Path
from typing import ClassVar, cast, override

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Container, Horizontal, Vertical
from textual.css.query import NoMatches
from textual.markup import escape
from textual.widgets import DataTable, OptionList
from tidalapi.media import Quality

from playback.queue import PlayQueue
from playback.resume import ResumeState
from terminal_ui.modals import (
    DeviceScreen,
    HelpScreen,
    QualityScreen,
    SearchChoice,
    SearchScreen,
)
from terminal_ui.protocols import AppWithExtended
from terminal_ui.user_settings import UserSettings
from terminal_ui.utils import _TRACK_TITLE_MAX, normalize_text, trunc
from terminal_ui.widgets.player_footer import PlayerFooter
from terminal_ui.widgets.sidebar import LibrarySidebar
from terminal_ui.widgets.track_table import TrackTable
from tidal_api.cover_art import CoverArtStore
from tidal_api.errors import TidalError, TrackUnavailableError, classify
from tidal_api.models import CachedTrack
from tidal_api.provider import TidalDataProvider
from tidal_api.quality import quality_from_name, short_label
from tidal_api.stream_resolver import StreamUrlResolver

logger = logging.getLogger(__name__)

_SEEK_STEP_SECONDS = 5
_MAX_AUTO_SKIPS = 5


class MainContainer(Container):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+l", "toggle_sidebar", "Sidebar Toggle", priority=True),
        Binding("l", "focus_sidebar", "Focus Library", priority=True),
        Binding("a", "focus_artists", "Focus Artists", priority=True),
        Binding("b", "focus_albums", "Focus Albums", priority=True),
        Binding("t", "focus_table", "Focus Table", priority=True),
        Binding("/", "search", "Search", priority=True),
        Binding("s", "toggle_sort", "Sort", priority=True),
        Binding("space", "toggle_playback", "Play/Pause", priority=True),
        Binding("n", "next_track", "Next", priority=True),
        Binding("p", "prev_track", "Prev", priority=True),
        Binding("r", "toggle_shuffle", "Shuffle", priority=True),
        Binding("u", "volume_up", "Vol+", priority=True),
        Binding("d", "volume_down", "Vol-", priority=True),
        Binding("left", "seek_back", "Seek -5s", priority=True),
        Binding("right", "seek_forward", "Seek +5s", priority=True),
        Binding("o", "show_device_picker", "Output Device", priority=True),
        Binding("q", "show_quality_picker", "Audio Quality", priority=True),
        Binding("ctrl+r", "refresh_library", "Refresh Library", priority=True),
        Binding("?", "show_help", "Help", priority=True),
    ]

    data_provider: TidalDataProvider
    active_menu_selection: str
    current_playlist_id: str | None
    newest_first: bool

    loaded_tracks: list[CachedTrack]

    def __init__(
        self,
        data_provider: TidalDataProvider,
        settings_file: Path | None = None,
        resume_file: Path | None = None,
        cover_dir: Path | None = None,
        id: str | None = None,
    ) -> None:
        super().__init__(id=id)
        self.data_provider = data_provider
        self._resolver = StreamUrlResolver(data_provider)
        self._covers = CoverArtStore(cover_dir) if cover_dir else None
        self._settings_file = settings_file
        self._resume_file = resume_file
        self._settings = (
            UserSettings.load(settings_file) if settings_file else UserSettings()
        )

        self.active_menu_selection = "fav"
        self.current_playlist_id = None
        self.current_artist_id: int | None = None
        self.current_album_id: int | None = None
        self.newest_first = self._settings.newest_first

        self.queue = PlayQueue()
        self.queue.set_shuffle(self._settings.shuffle_mode)
        self.loaded_tracks = []
        self._play_gen = 0
        self._skip_streak = 0
        self._skipping = False
        self._username: str | None = None

    def _get_playing_track_id(self) -> int | None:
        current = self.queue.current
        return current.id if current else None

    @property
    def _app(self) -> AppWithExtended:
        return cast(AppWithExtended, cast(object, self.app))

    @override
    def compose(self) -> ComposeResult:
        with Vertical(id="main-ui-wrapper"):
            with Horizontal(id="center-area"):
                yield LibrarySidebar(id="sidebar-wrapper")
                yield TrackTable(id="table-wrapper")
            yield PlayerFooter(self._app.player, id="footer-box")

    def _save_settings(self) -> None:
        if self._settings_file:
            self._settings.save(self._settings_file)

    def _breadcrumb(self, section: str) -> str:
        """Build a coloured breadcrumb: Tidal TUI > username > section.

        Falls back to the short form (no username) when the table wrapper is
        too narrow to display the full string without clipping.
        """
        if self._username:
            full_plain = f"Tidal TUI > {self._username} > {section}"
            try:
                w = self.query_one("#table-wrapper").size.width
                # Border chars (2) + one space of padding each side (2) = 4
                available = w - 4 if w > 0 else len(full_plain) + 1
            except Exception:
                available = len(full_plain) + 1  # assume it fits

            user_part = (
                f" > [#5e81ac]{escape(self._username)}[/]"
                if len(full_plain) <= available
                else ""
            )
        else:
            user_part = ""
        return f"[#b48ead]Tidal TUI[/]{user_part} > [#81a1c1]{section}[/]"

    def on_mount(self) -> None:
        # Restore persisted volume and output device
        self._app.player.set_volume(self._settings.volume)
        if self._settings.output_device:
            self._app.player.set_audio_device(self._settings.output_device)
        if self._settings.audio_quality:
            self.data_provider.set_audio_quality(
                quality_from_name(self._settings.audio_quality)
            )
        self._show_quality()
        # Resolve username (may be None until session is validated)
        self._username = self.data_provider.get_username()
        self.query_one("#table-wrapper").border_title = self._breadcrumb("My Favorites")
        self.query_one("#library-menu").focus()

        sidebar = self.query_one(LibrarySidebar)
        if self.data_provider.playlists_cached:
            sidebar.populate(self.data_provider.get_user_playlists(self.newest_first))
            if (
                self.active_menu_selection == "fav"
                and self.data_provider.favorites_cached
            ):
                tracks = self.data_provider.get_favorite_tracks(self.newest_first)
                self.loaded_tracks = tracks
                self.query_one(TrackTable).populate(
                    tracks, self._get_playing_track_id()
                )
        if self.data_provider.artists_cached:
            sidebar.populate_artists(self.data_provider.get_followed_artists())
        if self.data_provider.albums_cached:
            sidebar.populate_albums(self.data_provider.get_favorite_albums())

        self.refresh_cache_and_sidebar()
        self._app.show_status("Syncing library...")
        self._restore_playback()

    def _restore_playback(self) -> None:
        """Load last session's track paused at its saved position."""
        state = ResumeState.load(self._resume_file) if self._resume_file else None
        track = state and self.data_provider.get_cached_track(state.track_id)
        if not state or not track:
            return
        if not self.queue.load(self.loaded_tracks, track.id):
            self.queue.load([track], track.id)
        self._play(track, start_at=state.position, paused=True)

    def save_resume_state(self) -> None:
        """Persist the current track and position; call before the player is stopped."""
        current = self.queue.current
        if current and self._resume_file:
            ResumeState(current.id, self._app.player.current_time).save(
                self._resume_file
            )

    def _update_table_cursor(self) -> None:
        try:
            table = self.query_one("#main-table", DataTable)
            table.move_cursor(row=self.queue.index)
        except NoMatches:
            pass

    # ── Event handlers ──────────────────────────────────────────────────────────

    @on(OptionList.OptionSelected, "#library-menu")
    def handle_menu_selection(self, event: OptionList.OptionSelected) -> None:
        if not event.option.id:
            return

        option_id = str(event.option.id)
        if option_id == "fav":
            self.active_menu_selection = "fav"
            self.current_playlist_id = None
            self.query_one("#table-wrapper").border_title = self._breadcrumb(
                "My Favorites"
            )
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
            self.query_one("#table-wrapper").border_title = self._breadcrumb(
                clean_breadcrumb
            )
            self.load_playlist_tracks(self.current_playlist_id)

        self.query_one("#main-table").focus()

    @on(OptionList.OptionSelected, "#artists-menu")
    def handle_artist_selection(self, event: OptionList.OptionSelected) -> None:
        if not event.option.id:
            return

        option_id = str(event.option.id)
        if not option_id.startswith("ar_"):
            return

        artist_id = int(option_id[3:])
        self.active_menu_selection = "artist"
        self.current_artist_id = artist_id
        self.current_playlist_id = None

        artist_name = "Artist"
        for a in self.data_provider.get_followed_artists():
            if a.id == artist_id:
                artist_name = a.name
                break

        self.query_one("#table-wrapper").border_title = self._breadcrumb(
            escape(normalize_text(artist_name))
        )
        self.load_artist_tracks(artist_id)
        self.query_one("#main-table").focus()

    @on(OptionList.OptionSelected, "#albums-menu")
    def handle_album_selection(self, event: OptionList.OptionSelected) -> None:
        option_id = str(event.option.id or "")
        if not option_id.startswith("al_"):
            return

        album_id = int(option_id[3:])
        album_name = next(
            (
                a.name
                for a in self.data_provider.get_favorite_albums()
                if a.id == album_id
            ),
            "Album",
        )
        self._open_album(album_id, album_name)
        self.query_one("#main-table").focus()

    def _open_album(self, album_id: int, name: str) -> None:
        self.active_menu_selection = "album"
        self.current_album_id = album_id
        self.query_one("#table-wrapper").border_title = self._breadcrumb(
            escape(normalize_text(name))
        )
        self.load_album_tracks(album_id)

    def _open_search_choice(self, choice: SearchChoice | None) -> None:
        if choice is None:
            return
        label = escape(normalize_text(choice.label))
        table_wrapper = self.query_one("#table-wrapper")
        if choice.kind == "track":
            self.active_menu_selection = "search"
            table_wrapper.border_title = self._breadcrumb("Search")
            self.loaded_tracks = choice.tracks
            self.query_one(TrackTable).populate(choice.tracks, None)
            track = next(t for t in choice.tracks if t.id == int(choice.id))
            self.queue.load(choice.tracks, track.id)
            self._play(track)
        elif choice.kind == "artist":
            self.active_menu_selection = "artist"
            self.current_artist_id = int(choice.id)
            self.current_playlist_id = None
            table_wrapper.border_title = self._breadcrumb(label)
            self.load_artist_tracks(self.current_artist_id)
        elif choice.kind == "album":
            self._open_album(int(choice.id), choice.label)
        elif choice.kind == "playlist":
            self.active_menu_selection = "playlist"
            self.current_playlist_id = str(choice.id)
            table_wrapper.border_title = self._breadcrumb(label)
            self.load_playlist_tracks(self.current_playlist_id)
        self.query_one("#main-table").focus()

    @on(DataTable.RowSelected, "#main-table")
    def handle_row_selection(self, event: DataTable.RowSelected) -> None:
        row_key = str(event.row_key.value)
        track_id = int(row_key)

        track = self.data_provider.get_cached_track(track_id)
        if track:
            self.queue.load(self.loaded_tracks, track_id)
            self._play(track)
        else:
            self._app.show_status("Track info not found.", True)

    # ── Background workers ───────────────────────────────────────────────────────

    def _report_error(self, exc: BaseException) -> None:
        """Toast a failure from a worker thread."""
        self.app.call_from_thread(self._app.report_error, classify(exc))

    @work(thread=True)
    def refresh_cache_and_sidebar(self, force: bool = False) -> None:
        """Revalidate cache entries older than the TTL (all of them if `force`) and redraw."""
        try:
            self.data_provider.refresh_core_library(force)
            playlists = self.data_provider.get_user_playlists(
                newest_first=self.newest_first
            )
            artists = self.data_provider.get_followed_artists()
            albums = self.data_provider.get_favorite_albums()
            sidebar = self.query_one(LibrarySidebar)
            self.app.call_from_thread(sidebar.populate, playlists)
            self.app.call_from_thread(sidebar.populate_artists, artists)
            self.app.call_from_thread(sidebar.populate_albums, albums)

            if self.active_menu_selection == "fav":
                self.load_favorites()
            elif self.active_menu_selection == "playlist" and self.current_playlist_id:
                self.load_playlist_tracks(self.current_playlist_id)
            elif self.active_menu_selection == "artist" and self.current_artist_id:
                self.load_artist_tracks(self.current_artist_id, force)
            elif self.active_menu_selection == "album" and self.current_album_id:
                self.load_album_tracks(self.current_album_id, force)

            self.data_provider.refresh_all_playlist_tracks(force)
            if force:
                self.app.call_from_thread(self._app.toast, "Library refreshed.")
        except Exception as e:
            logger.warning(f"Background cache refresh failed: {e}")
            self._report_error(e)

    def _play(
        self, track: CachedTrack, start_at: float = 0.0, paused: bool = False
    ) -> None:
        """Bump the playback generation (UI thread), then start the worker."""
        self._play_gen += 1
        if not self._skipping:
            self._skip_streak = 0
        if self._resume_file:
            ResumeState(track.id, start_at).save(self._resume_file)
        self._start_playback_worker(self._play_gen, track, start_at, paused)

    def on_track_ended(self, gen: int) -> None:
        """Auto-advance only if the track that ended is still the current one."""
        if gen == self._play_gen:
            self.action_next_track()

    def on_playback_error(self, gen: int) -> None:
        """VLC failed mid-stream; treat it like an unavailable track."""
        track = self.queue.current
        if gen == self._play_gen and track:
            self._handle_playback_error(TrackUnavailableError(), track, auto_skip=True)

    def _handle_playback_error(
        self, err: TidalError, track: CachedTrack, auto_skip: bool
    ) -> None:
        """Skip an unavailable track (bounded, so a dead queue cannot loop); report anything else."""
        if (
            auto_skip
            and isinstance(err, TrackUnavailableError)
            and self._skip_streak < _MAX_AUTO_SKIPS
        ):
            self._skip_streak += 1
            self._app.toast(f"Skipping unavailable track: {track.name}", "warning")
            self._skipping = True
            try:
                self.action_next_track()
            finally:
                self._skipping = False
            return
        self._skip_streak = 0
        self._app.report_error(err)

    @work(thread=True)
    def _start_playback_worker(
        self, gen: int, track: CachedTrack, start_at: float, paused: bool
    ) -> None:
        self.app.call_from_thread(self._app.show_status, "Acquiring Stream...")

        try:
            url = self._resolver.resolve(track.id)
        except Exception as e:
            if gen == self._play_gen:
                self.app.call_from_thread(
                    self._handle_playback_error, classify(e), track, not paused
                )
            return
        if gen != self._play_gen:
            return  # superseded by a newer playback request

        self._app.player.play_track(
            url,
            trunc(track.name, _TRACK_TITLE_MAX),
            track.duration,
            gen,
            start_at,
            paused,
        )
        self.app.call_from_thread(
            self.query_one(TrackTable).refresh_marker,
            self.loaded_tracks,
            self._get_playing_track_id(),
        )
        self.app.call_from_thread(self._app.show_status, "Playback Initialized.")
        self._show_cover(gen, track)

        upcoming = self.queue.peek_next()
        if upcoming and gen == self._play_gen:
            self._resolver.prefetch(upcoming.id)

    def _show_cover(self, gen: int, track: CachedTrack) -> None:
        """Worker thread: fetch the track's cover and show it unless playback moved on."""
        cover = (
            self._covers.get(track.cover_id)
            if self._covers and track.cover_id
            else None
        )
        if gen == self._play_gen:
            self.app.call_from_thread(self.query_one(PlayerFooter).set_cover, cover)

    @work(thread=True)
    def load_favorites(self) -> None:
        self.app.call_from_thread(self.query_one(TrackTable).set_loading, True)
        try:
            tracks = self.data_provider.get_favorite_tracks(
                newest_first=self.newest_first
            )
            self.loaded_tracks = tracks
            self.app.call_from_thread(
                self.query_one(TrackTable).populate,
                tracks,
                self._get_playing_track_id(),
            )
        except Exception as e:
            logger.error(f"Error loading favorites: {e}")
            self._report_error(e)
        finally:
            self.app.call_from_thread(self.query_one(TrackTable).set_loading, False)

    @work(thread=True)
    def load_artist_tracks(self, artist_id: int, force: bool = False) -> None:
        self.app.call_from_thread(self.query_one(TrackTable).set_loading, True)
        try:
            tracks = self.data_provider.get_artist_tracks(artist_id, force)
            self.loaded_tracks = tracks
            self.app.call_from_thread(
                self.query_one(TrackTable).populate,
                tracks,
                self._get_playing_track_id(),
            )
        except Exception as e:
            logger.error(f"Error loading artist tracks: {e}")
            self._report_error(e)
        finally:
            self.app.call_from_thread(self.query_one(TrackTable).set_loading, False)

    @work(thread=True)
    def load_album_tracks(self, album_id: int, force: bool = False) -> None:
        self.app.call_from_thread(self.query_one(TrackTable).set_loading, True)
        try:
            tracks = self.data_provider.get_album_tracks(album_id, force)
            self.loaded_tracks = tracks
            self.app.call_from_thread(
                self.query_one(TrackTable).populate,
                tracks,
                self._get_playing_track_id(),
            )
        except Exception as e:
            logger.error(f"Error loading album tracks: {e}")
            self._report_error(e)
        finally:
            self.app.call_from_thread(self.query_one(TrackTable).set_loading, False)

    @work(thread=True)
    def load_playlist_tracks(self, playlist_id: str) -> None:
        self.app.call_from_thread(self.query_one(TrackTable).set_loading, True)
        try:
            tracks = self.data_provider.get_playlist_tracks(
                playlist_id, newest_first=self.newest_first
            )
            self.loaded_tracks = tracks
            self.app.call_from_thread(
                self.query_one(TrackTable).populate,
                tracks,
                self._get_playing_track_id(),
            )
        except Exception as e:
            logger.error(f"Error loading playlist tracks: {e}")
            self._report_error(e)
        finally:
            self.app.call_from_thread(self.query_one(TrackTable).set_loading, False)

    # ── Actions ──────────────────────────────────────────────────────────────────

    def action_toggle_sidebar(self) -> None:
        visible = self.query_one(LibrarySidebar).toggle_visible()
        if not visible:
            self.query_one("#main-table").focus()

    def action_focus_sidebar(self) -> None:
        if self.active_menu_selection == "playlist" and self.current_playlist_id:
            target_id = f"pl_{self.current_playlist_id}"
        else:
            target_id = "fav"
        self.query_one(LibrarySidebar).focus_option(target_id)

    def action_focus_artists(self) -> None:
        from textual.widgets.option_list import OptionDoesNotExist

        menu = self.query_one("#artists-menu", OptionList)
        menu.focus()
        if self.current_artist_id:
            try:
                menu.highlighted = menu.get_option_index(f"ar_{self.current_artist_id}")
            except OptionDoesNotExist:
                pass
        elif menu.option_count > 0:
            menu.highlighted = 0
            first_option = menu.get_option_at_index(0)
            if first_option.id and str(first_option.id).startswith("ar_"):
                artist_id = int(str(first_option.id)[3:])
                self.current_artist_id = artist_id
                self.active_menu_selection = "artist"
                self.current_playlist_id = None
                artist_name = "Artist"
                for a in self.data_provider.get_followed_artists():
                    if a.id == artist_id:
                        artist_name = a.name
                        break
                self.query_one("#table-wrapper").border_title = self._breadcrumb(
                    escape(normalize_text(artist_name))
                )
                self.load_artist_tracks(artist_id)

    def action_focus_albums(self) -> None:
        menu = self.query_one("#albums-menu", OptionList)
        menu.focus()
        if menu.option_count > 0 and menu.highlighted is None:
            menu.highlighted = 0

    def action_focus_table(self) -> None:
        self.query_one("#main-table").focus()

    def action_search(self) -> None:
        self.app.push_screen(
            SearchScreen(self.data_provider.search), self._open_search_choice
        )

    def action_refresh_library(self) -> None:
        self._app.toast("Refreshing library...")
        self.refresh_cache_and_sidebar(force=True)

    def action_show_help(self) -> None:
        self.app.push_screen(HelpScreen())

    def action_show_device_picker(self) -> None:
        self._app.show_status("Loading devices...")
        self._fetch_and_show_device_picker()

    @work(thread=True)
    def _fetch_and_show_device_picker(self) -> None:
        devices = self._app.player.get_audio_devices()
        current = self._settings.output_device or ""

        def on_device_selected(device_id: str | None) -> None:
            if device_id is None:
                return
            self._app.player.set_audio_device(device_id or None)
            self._settings.output_device = device_id or None
            self._save_settings()
            label = "System Default" if not device_id else device_id
            for did, desc in devices:
                if did == device_id:
                    label = desc
                    break
            self._app.show_status(f"Output: {label} (next track)")

        self.app.call_from_thread(
            self.app.push_screen, DeviceScreen(devices, current), on_device_selected
        )

    def _show_quality(self) -> None:
        self.query_one(PlayerFooter).set_quality(
            short_label(self.data_provider.audio_quality)
        )

    def action_show_quality_picker(self) -> None:
        def on_quality_selected(quality: Quality | None) -> None:
            if quality is None:
                return
            self.data_provider.set_audio_quality(quality)
            self._resolver.invalidate()
            self._settings.audio_quality = quality.name
            self._save_settings()
            self._show_quality()
            self._app.show_status(f"Quality: {short_label(quality)} (next track)")

        self.app.push_screen(
            QualityScreen(self.data_provider.audio_quality), on_quality_selected
        )

    def action_toggle_playback(self) -> None:
        player = self._app.player

        if not player.current_track_name and self.loaded_tracks:
            try:
                table = self.query_one("#main-table", DataTable)
                row_idx = table.cursor_coordinate.row
                if 0 <= row_idx < len(self.loaded_tracks):
                    track = self.loaded_tracks[row_idx]
                    self.queue.load(self.loaded_tracks, track.id)
                    self._play(track)
                    return
            except Exception as e:
                logger.error(f"Could not initiate playback from selection: {e}")

        player.toggle_playback()
        self.save_resume_state()

    def action_next_track(self) -> None:
        track = self.queue.advance()
        if track:
            self._play(track)
            self._update_table_cursor()

    def action_prev_track(self) -> None:
        track = self.queue.previous()
        if track:
            self._play(track)
            self._update_table_cursor()

    def action_seek_back(self) -> None:
        self._app.player.seek(-_SEEK_STEP_SECONDS)

    def action_seek_forward(self) -> None:
        self._app.player.seek(_SEEK_STEP_SECONDS)

    def action_toggle_shuffle(self) -> None:
        self.queue.set_shuffle(not self.queue.shuffle)
        self._settings.shuffle_mode = self.queue.shuffle
        self._save_settings()
        label = "[#a3be8c]ON[/]" if self.queue.shuffle else "[#4c566a]OFF[/]"
        self._app.show_status(f"Shuffle: {label}")

    def action_volume_up(self) -> None:
        player = self._app.player
        new_vol = min(100, player.get_volume() + 5)
        player.set_volume(new_vol)
        self._settings.volume = new_vol
        self._save_settings()
        self._app.show_status(f"Volume: {new_vol}%")

    def action_volume_down(self) -> None:
        player = self._app.player
        new_vol = max(0, player.get_volume() - 5)
        player.set_volume(new_vol)
        self._settings.volume = new_vol
        self._save_settings()
        self._app.show_status(f"Volume: {new_vol}%")

    def action_toggle_sort(self) -> None:
        self.newest_first = not self.newest_first
        self._settings.newest_first = self.newest_first
        self._save_settings()
        label = "Newest first" if self.newest_first else "Oldest first"
        self._app.show_status(f"Sort: {label}")

        if self.active_menu_selection == "fav":
            self.load_favorites()
        elif self.active_menu_selection == "playlist" and self.current_playlist_id:
            self.load_playlist_tracks(self.current_playlist_id)
