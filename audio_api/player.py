import logging
import threading
import time
from enum import Enum, auto
from typing import Any, Callable

import vlc

logger = logging.getLogger(__name__)


class PlayerState(Enum):
    IDLE = auto()
    BUFFERING = auto()
    PLAYING = auto()
    PAUSED = auto()


class TidalPlayer:
    def __init__(
        self,
        on_track_end: Callable[[], None] | None = None,
        vlc_flags: str = "--no-video --quiet --drop-late-frames",
    ) -> None:
        self.current_track_name: str | None = None
        self.duration: int = 0
        self.current_time: float = 0.0
        self.state: PlayerState = PlayerState.IDLE
        self.on_track_end = on_track_end

        self._state_lock = threading.Lock()
        self._vlc_instance: Any = vlc.Instance(vlc_flags)
        self._player: Any = self._vlc_instance.media_player_new()

        self._event_manager: Any = self._player.event_manager()
        self._event_manager.event_attach(
            vlc.EventType.MediaPlayerEndReached,  # type: ignore[attr-defined]
            self._vlc_end_callback,
        )

        self._monitor_thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    def _vlc_end_callback(self, event: vlc.Event) -> None:
        logger.info("VLC Event: MediaPlayerEndReached triggered.")
        if self.on_track_end:
            threading.Thread(target=self.on_track_end, daemon=True).start()

    def play_track(self, url: str, name: str, duration: int) -> None:
        self.stop()
        self.current_track_name = name
        self.duration = duration
        with self._state_lock:
            self.current_time = 0.0
            self.state = PlayerState.BUFFERING

        self._stop_event.clear()

        logger.info(f"Delegating stream playback to VLC: {name}")
        media = self._vlc_instance.media_new(url)
        self._player.set_media(media)
        self._player.play()

        self._monitor_thread = threading.Thread(
            target=self._monitor_worker, daemon=True
        )
        self._monitor_thread.start()

    def _monitor_worker(self) -> None:
        try:
            while not self._stop_event.is_set():
                vlc_state = self._player.get_state()  # VLC call outside lock

                with self._state_lock:
                    if vlc_state == vlc.State.Playing:  # type: ignore[attr-defined]
                        self.state = PlayerState.PLAYING
                    elif vlc_state == vlc.State.Paused:  # type: ignore[attr-defined]
                        self.state = PlayerState.PAUSED
                    elif vlc_state in (  # type: ignore[attr-defined]
                        vlc.State.Ended,  # type: ignore[attr-defined]
                        vlc.State.Error,  # type: ignore[attr-defined]
                        vlc.State.Stopped,  # type: ignore[attr-defined]
                    ):
                        self.state = PlayerState.IDLE
                        break
                    elif vlc_state == vlc.State.Buffering:  # type: ignore[attr-defined]
                        self.state = PlayerState.BUFFERING
                    is_playing = self.state == PlayerState.PLAYING

                if is_playing:
                    ms_time = self._player.get_time()  # VLC call outside lock
                    if ms_time > 0:
                        with self._state_lock:
                            self.current_time = ms_time / 1000.0

                time.sleep(0.25)
        except Exception as e:
            logger.error(f"Player monitor exception encountered: {e}")

    def toggle_playback(self) -> None:
        if not self.current_track_name:
            return

        with self._state_lock:
            is_playing = self.state == PlayerState.PLAYING

        # VLC call outside lock to avoid blocking monitor thread
        if is_playing:
            self._player.pause()
        else:
            self._player.play()

    def get_volume(self) -> int:
        """Return current VLC volume (0–100)."""
        return int(self._player.audio_get_volume())  # type: ignore[attr-defined]

    def set_volume(self, volume: int) -> None:
        """Set VLC volume, clamped to 0–100."""
        self._player.audio_set_volume(  # type: ignore[attr-defined]
            max(0, min(100, volume))
        )

    def stop(self) -> None:
        self._stop_event.set()
        self._player.stop()

        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=1.0)

        with self._state_lock:
            self.state = PlayerState.IDLE
            self.current_time = 0.0
        self.current_track_name = None
