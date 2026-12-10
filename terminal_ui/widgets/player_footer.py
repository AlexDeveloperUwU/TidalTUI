import logging
import time
from typing import override

from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.css.query import NoMatches
from textual.markup import escape
from textual.widgets import Label

from audio_api.player import PlayerState, TidalPlayer
from terminal_ui.utils import faced, format_duration, trunc

logger = logging.getLogger(__name__)

_QUALITY_SHOWN_SECONDS = 3.0
_MASCOT_TICK_SECONDS = 0.05
_DEFAULT_BPM = 100
_PLAYING = "♪┏(・o・)┛♪"
_DISCO_OFF_BEAT = "#4c566a"
_DISCO_COLORS = ("#bf616a", "#d08770", "#ebcb8b", "#a3be8c", "#88c0d0", "#b48ead")
_PAUSED = "(´-ω-`) zzZ"
_BUFFERING = "(◔_◔)"
_IDLE = "(・ω・)"


class PlayerFooter(Horizontal):
    """Owns the footer area: player info display, shortcuts label, status label."""

    def __init__(self, player: TidalPlayer, id: str | None = None) -> None:
        super().__init__(id=id)
        self._player = player
        self._quality = ""
        self._quality_until = 0.0
        self._bpm: int | None = None
        self._beat_origin = 0.0
        self._step = -1
        self._pulse_lit = True
        self._disco_color = 0

    @override
    def compose(self) -> ComposeResult:
        yield Label("Choose a track to play", id="player-info")
        with Horizontal(id="footer-right"):
            yield Label("", id="quality-text", markup=False)
            yield Label(
                self._render_shortcuts(),
                id="shortcuts-text",
            )
            yield Label("", id="status-text")

    def on_mount(self) -> None:
        self.set_interval(0.5, self.update_player_info)
        self.set_interval(_MASCOT_TICK_SECONDS, self._update_mascot)

    def set_quality(self, label: str) -> None:
        """Show `[label]` for a few seconds, then let the mascot take its place."""
        self._quality = label
        self._quality_until = time.monotonic() + _QUALITY_SHOWN_SECONDS
        self._update_mascot()

    def _kaomoji_on(self) -> bool:
        return bool(getattr(self.app, "kaomoji", False))

    def set_bpm(self, bpm: int | None) -> None:
        """Tempo of the current track; the disco bar pulses to it, starting from now."""
        self._bpm = bpm
        self._beat_origin = time.monotonic()

    def _pulse_on_beat(self) -> None:
        """Disco bar: flash on each beat and dim on the off-beat, moving to the next color every beat."""
        half_beat = 30 / (self._bpm or _DEFAULT_BPM)
        step = int((time.monotonic() - self._beat_origin) / half_beat)
        if step == self._step:
            return
        self._step = step
        self._pulse_lit = step % 2 == 0
        if self._pulse_lit:
            self._disco_color = (self._disco_color + 1) % len(_DISCO_COLORS)
        self.update_player_info()

    def _update_mascot(self) -> None:
        """Fill the quality slot: the quality while fresh, else a kaomoji matching the player state."""
        state = self._player.state
        if state == PlayerState.PLAYING and getattr(self.app, "disco", False):
            self._pulse_on_beat()
        if time.monotonic() < self._quality_until or not self._kaomoji_on():
            text = f"[{self._quality}]"
        elif state == PlayerState.PLAYING:
            text = _PLAYING
        elif state == PlayerState.PAUSED:
            text = _PAUSED
        elif state == PlayerState.BUFFERING:
            text = _BUFFERING
        else:
            text = _IDLE
        try:
            self.query_one("#quality-text", Label).update(text)
        except NoMatches:
            pass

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
            info.update(faced(self.app, "Play something!", "(＾▽＾)"))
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
        bar_color = (
            (_DISCO_COLORS[self._disco_color] if self._pulse_lit else _DISCO_OFF_BEAT)
            if getattr(self.app, "disco", False)
            else "#88c0d0"
        )
        bar_visual = f"[{bar_color}][{bar_filled}{bar_empty}][/]"

        cur_str = format_duration(int(self._player.current_time))
        dur_str = format_duration(int(self._player.duration))

        info.update(
            f"[#ebcb8b]{status_icon}[/] [#eceff4]{safe_name}[/]  {bar_visual}  "
            f"[#8fbcbb]{cur_str}[/] / [#8fbcbb]{dur_str}[/]"
        )
