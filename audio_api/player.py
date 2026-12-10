import logging
import threading
import time
from collections.abc import Callable
from enum import Enum, auto
from typing import Any

import vlc

from audio_api.devices import list_output_devices

# Alias typed as Any so attribute access on vlc enums is unchecked by pyright.
# python-vlc ships incomplete stubs (State, EventType members are missing).
_vlc: Any = vlc

logger = logging.getLogger(__name__)


class PlayerState(Enum):
    IDLE = auto()
    BUFFERING = auto()
    PLAYING = auto()
    PAUSED = auto()


class TidalPlayer:
    def __init__(
        self,
        on_track_end: Callable[[int], None] | None = None,
        on_error: Callable[[int], None] | None = None,
        vlc_flags: str = "--no-video --quiet --drop-late-frames",
    ) -> None:
        self.current_track_name: str | None = None
        self.duration: int = 0
        self.current_time: float = 0.0
        self.state: PlayerState = PlayerState.IDLE
        self.on_track_end = on_track_end
        self.on_error = on_error
        self._track_gen = 0
        self._pause_on_start = False

        self._state_lock = threading.Lock()
        self._vlc_instance: Any = vlc.Instance(vlc_flags)
        self._player: Any = self._vlc_instance.media_player_new()

        self._event_manager: Any = self._player.event_manager()
        self._event_manager.event_attach(
            _vlc.EventType.MediaPlayerEndReached,
            self._vlc_end_callback,
        )

        self._monitor_thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    def _vlc_end_callback(self, event: Any) -> None:
        logger.info("VLC Event: MediaPlayerEndReached triggered.")
        if self.on_track_end:
            threading.Thread(
                target=self.on_track_end, args=(self._track_gen,), daemon=True
            ).start()

    def play_track(
        self,
        url: str,
        name: str,
        duration: int,
        gen: int = 0,
        start_at: float = 0.0,
        paused: bool = False,
    ) -> None:
        """Play a stream; `gen` is echoed to `on_track_end` so stale ends can be ignored.

        `start_at` is the initial position in seconds. With `paused`, playback is
        paused as soon as VLC reports it is playing, so a brief audio blip is possible.
        """
        self.stop()
        self._track_gen = gen
        self.current_track_name = name
        self.duration = duration
        self._pause_on_start = paused
        with self._state_lock:
            self.current_time = start_at
            self.state = PlayerState.BUFFERING

        self._stop_event.clear()

        logger.info(f"Delegating stream playback to VLC: {name}")
        media = self._vlc_instance.media_new(url)
        if start_at > 0:
            media.add_option(f":start-time={start_at:.3f}")
        self._player.set_media(media)
        self._player.play()

        self._monitor_thread = threading.Thread(
            target=self._monitor_worker, daemon=True
        )
        self._monitor_thread.start()

    def _monitor_worker(self) -> None:
        failed = False
        try:
            while not self._stop_event.is_set():
                vlc_state = self._player.get_state()  # VLC call outside lock

                if vlc_state == _vlc.State.Playing and self._pause_on_start:
                    self._pause_on_start = False
                    self._player.set_pause(1)
                    vlc_state = _vlc.State.Paused

                with self._state_lock:
                    if vlc_state == _vlc.State.Playing:
                        self.state = PlayerState.PLAYING
                    elif vlc_state == _vlc.State.Paused:
                        self.state = PlayerState.PAUSED
                    elif vlc_state in (
                        _vlc.State.Ended,
                        _vlc.State.Error,
                        _vlc.State.Stopped,
                    ):
                        self.state = PlayerState.IDLE
                        failed = vlc_state == _vlc.State.Error
                        break
                    elif vlc_state == _vlc.State.Buffering:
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

        if failed and self.on_error:
            logger.error("VLC reported a playback error.")
            # Own thread: the handler restarts playback, which joins this monitor.
            threading.Thread(
                target=self.on_error, args=(self._track_gen,), daemon=True
            ).start()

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

    def seek(self, delta_s: float) -> None:
        """Move the playhead by `delta_s` seconds, clamped to the track bounds."""
        if not self.current_track_name:
            return
        with self._state_lock:
            target = self.current_time + delta_s
        upper = max(0.0, self.duration - 1)
        target = max(0.0, min(upper, target))
        self._player.set_time(int(target * 1000))
        with self._state_lock:
            self.current_time = target

    def get_volume(self) -> int:
        """Return current VLC volume (0–100)."""
        return int(self._player.audio_get_volume())  # type: ignore[attr-defined]

    def set_volume(self, volume: int) -> None:
        """Set VLC volume, clamped to 0–100."""
        self._player.audio_set_volume(  # type: ignore[attr-defined]
            max(0, min(100, volume))
        )

    def get_audio_devices(self) -> list[tuple[str, str]]:
        """Return [(device_id, label), ...], always starting with 'System Default'."""
        return [("", "System Default"), *list_output_devices(self._player)]

    def set_audio_device(self, device_id: str | None) -> None:
        """Set the audio output device. None or '' selects the system default."""
        try:
            self._player.audio_output_device_set(None, device_id or None)  # type: ignore[attr-defined]
            logger.info(f"Audio device set: {device_id!r}")
        except Exception as e:
            logger.warning(f"Failed to set audio device: {e}")

    def stop(self) -> None:
        self._stop_event.set()
        self._player.stop()

        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=1.0)

        with self._state_lock:
            self.state = PlayerState.IDLE
            self.current_time = 0.0
        self.current_track_name = None
