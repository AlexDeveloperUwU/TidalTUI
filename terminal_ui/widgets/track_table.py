import contextlib
import logging
from typing import Any, override

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.css.query import NoMatches
from textual.markup import escape
from textual.widgets import DataTable

from terminal_ui.utils import (
    _TRACK_ALBUM_MAX,
    _TRACK_ARTIST_MAX,
    _TRACK_TITLE_MAX,
    format_duration,
    trunc,
)
from tidal_api.models import CachedTrack

logger = logging.getLogger(__name__)


class TrackTable(Vertical):
    """Widget that owns the track DataTable, the playing marker, and centering scroll."""

    def __init__(self, id: str | None = None) -> None:
        super().__init__(id=id)
        self._title_col_key: Any = None

    @override
    def compose(self) -> ComposeResult:
        yield DataTable(id="main-table")

    def on_mount(self) -> None:
        table = self.query_one("#main-table", DataTable)
        table.cursor_type = "row"
        table.zebra_stripes = False
        table.show_horizontal_lines = True  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]

    def set_loading(self, loading: bool) -> None:
        try:
            self.query_one("#main-table", DataTable).loading = loading
        except NoMatches:
            pass

    def _scroll_to_playing_row(self, table: DataTable[Any], row: int) -> None:
        """Move cursor to row and center it in the visible data area.

        Avoids private scroll_to_region complexity by computing scroll_y directly:
          virtual_y  = header_height + row   (each row has height=1)
          target_y   = virtual_y - (visible_height // 2)
        Clamped to 0 so rows near the top stay at the top gracefully.
        Two-phase so size/layout is settled before we read table.size.
        """

        def phase2_center() -> None:
            try:
                header_h = table.header_height if table.show_header else 0
                visible_h = table.size.height  # full widget height in rows
                # Virtual y of the row (header occupies y=0..header_h-1)
                row_virtual_y = header_h + row
                target_y = max(0, row_virtual_y - visible_h // 2)
                table.scroll_to(y=target_y, animate=True)
            except Exception as e:
                logger.debug(f"Could not center row {row}: {e}")

        def phase1_move() -> None:
            table.move_cursor(row=row, scroll=False)
            table.call_after_refresh(phase2_center)

        table.call_after_refresh(phase1_move)

    def _calculate_column_widths(
        self, tracks: list[CachedTrack]
    ) -> tuple[int, int, int]:
        """Calculate title, artist and album column widths from the content."""
        max_title_len = len("Title")
        max_artist_len = len("Artist")
        max_album_len = len("Album")

        for track in tracks:
            title_display = trunc(track.name, _TRACK_TITLE_MAX)
            artist_display = trunc(track.artist_name, _TRACK_ARTIST_MAX)
            album_display = trunc(track.album_name, _TRACK_ALBUM_MAX)

            max_title_len = max(
                max_title_len, len(title_display) + 2
            )  # +2 for "▶ " prefix
            max_artist_len = max(max_artist_len, len(artist_display))
            max_album_len = max(max_album_len, len(album_display))

        return max_title_len, max_artist_len, max_album_len

    def populate(self, tracks: list[CachedTrack], playing_id: int | None) -> None:
        table = self.query_one("#main-table", DataTable)

        # Remember where the user was before we rebuild, so syncs don't jump them
        saved_row = table.cursor_coordinate.row if table.row_count > 0 else 0

        table.clear(columns=True)

        # Calculate responsive column widths
        title_width, artist_width, album_width = self._calculate_column_widths(tracks)

        self._title_col_key = table.add_column("Title", width=title_width)
        table.add_column("Artist", width=artist_width)
        table.add_column("Album", width=album_width)
        table.add_column("Year", width=6)
        table.add_column("Duration", width=10)

        playing_row: int | None = None
        for i, track in enumerate(tracks):
            is_playing = track.id == playing_id
            prefix = "▶ " if is_playing else "  "
            table.add_row(
                escape(prefix + trunc(track.name, _TRACK_TITLE_MAX)),
                escape(trunc(track.artist_name, _TRACK_ARTIST_MAX)),
                escape(trunc(track.album_name, _TRACK_ALBUM_MAX)),
                str(track.year or ""),
                format_duration(track.duration),
                key=str(track.id),
            )
            if is_playing:
                playing_row = i

        if tracks:
            try:
                if playing_row is not None:
                    # A track is playing — center on it
                    self._scroll_to_playing_row(table, playing_row)
                else:
                    # No playing track — restore the user's previous position
                    restore = min(saved_row, len(tracks) - 1)
                    table.move_cursor(row=restore)
            except Exception as e:
                logger.warning(f"Could not set table cursor: {e}")

    def refresh_marker(
        self, loaded_tracks: list[CachedTrack], playing_id: int | None
    ) -> None:
        if self._title_col_key is None:
            return
        try:
            table = self.query_one("#main-table", DataTable)
            playing_row: int | None = None
            for i, track in enumerate(loaded_tracks):
                is_playing = track.id == playing_id
                prefix = "▶ " if is_playing else "  "
                with contextlib.suppress(Exception):
                    table.update_cell(
                        str(track.id),
                        self._title_col_key,
                        escape(prefix + trunc(track.name, _TRACK_TITLE_MAX)),
                    )
                if is_playing:
                    playing_row = i
            if playing_row is not None:
                self._scroll_to_playing_row(table, playing_row)
        except NoMatches:
            pass
