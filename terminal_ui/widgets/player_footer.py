import logging
from pathlib import Path
from typing import override

from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.css.query import NoMatches
from textual.markup import escape
from textual.widgets import Label
from textual_image.widget import Image

from audio_api.player import PlayerState, TidalPlayer
from terminal_ui.utils import format_duration, trunc

logger = logging.getLogger(__name__)


class PlayerFooter(Horizontal):
    """Owns the footer area: player info display, shortcuts label, status label."""

    def __init__(self, player: TidalPlayer, id: str | None = None) -> None:
        super().__init__(id=id)
        self._player = player

    @override
    def compose(self) -> ComposeResult:
        yield Image(id="cover-art")
        yield Label("Choose a track to play", id="player-info")
        with Horizontal(id="footer-right"):
            yield Label("", id="quality-text", markup=False)
            yield Label(
                self._render_shortcuts(),
                id="shortcuts-text",
            )
            yield Label("", id="status-text")

    def on_mount(self) -> None:
        self.query_one("#cover-art", Image).display = False
        self.set_interval(0.5, self.update_player_info)

    def set_cover(self, path: Path | None) -> None:
        """Show the cover at `path`, or hide the art slot when there is none."""
        cover = self.query_one("#cover-art", Image)
        try:
            cover.image = path
        except Exception as e:  # unreadable image file; not worth failing playback
            logger.warning(f"Could not display cover art: {e}")
            path = None
        cover.display = path is not None

    def set_quality(self, label: str) -> None:
        self.query_one("#quality-text", Label).update(f"[{label}]")

    def on_resize(self, event: events.Resize) -> None:
        try:
            self.query_one("#shortcuts-text", Label).update(
                self._render_shortcuts(event.size.width)
            )
        except NoMatches:
            pass

    def _render_shortcuts(self, width: int = 120) -> str:
        if width < 115:
            return escape("[?]")
        return escape("[?] Help")

    def update_player_info(self) -> None:
        try:
            info = self.query_one("#player-info", Label)
        except NoMatches:
            return

        if not self._player.current_track_name:
            info.update("Play something! (＾▽＾)")
            return

        app_size = getattr(self.app, "size", None)
        term_width = app_size.width if app_size else 120
        max_title_len = 35 if term_width >= 110 else 20
        safe_name = escape(trunc(self._player.current_track_name, max_title_len))

        if self._player.state == PlayerState.BUFFERING:
            info.update(
                f"[#ebcb8b][...][/] [#eceff4]{safe_name}[/]  [#88c0d0]Buffering track...[/]"
            )
            return

        status_icon = ">" if self._player.state == PlayerState.PLAYING else "||"

        progress = 0.0
        if self._player.duration > 0:
            progress = min(1.0, self._player.current_time / self._player.duration)

        bar_len = 25
        filled = int(progress * bar_len)
        bar_filled = "=" * filled
        bar_empty = "-" * (bar_len - filled)
        bar_visual = f"[#88c0d0][{bar_filled}{bar_empty}][/]"

        cur_str = format_duration(int(self._player.current_time))
        dur_str = format_duration(int(self._player.duration))

        info.update(
            f"[#ebcb8b]{status_icon}[/] [#eceff4]{safe_name}[/]  {bar_visual}  "
            f"[#8fbcbb]{cur_str}[/] / [#8fbcbb]{dur_str}[/]"
        )
