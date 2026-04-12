import logging
import threading
import time
from typing import Callable

import vlc

logger = logging.getLogger(__name__)


class TidalPlayer:
    def __init__(self, on_track_end: Callable[[], None] | None = None) -> None:
        self.current_track_name: str | None = None
        self.duration: int = 0
        self.current_time: float = 0.0
        self.is_playing: bool = False
        self.is_buffering: bool = False
        self.on_track_end = on_track_end

        self._vlc_instance = vlc.Instance("--no-video --quiet --drop-late-frames")
        self._player = self._vlc_instance.media_player_new()

        self._event_manager = self._player.event_manager()
        self._event_manager.event_attach(
            vlc.EventType.MediaPlayerEndReached, self._vlc_end_callback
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
        self.current_time = 0.0
        self.is_playing = False
        self.is_buffering = True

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
                state = self._player.get_state()

                if state == vlc.State.Playing:
                    self.is_buffering = False
                    self.is_playing = True
                elif state == vlc.State.Paused:
                    self.is_playing = False
                    self.is_buffering = False
                elif state in (vlc.State.Ended, vlc.State.Error, vlc.State.Stopped):
                    self.is_playing = False
                    self.is_buffering = False
                    break
                elif state == vlc.State.Buffering:
                    self.is_buffering = True
                    self.is_playing = False

                if self.is_playing:
                    ms_time = self._player.get_time()
                    if ms_time > 0:
                        self.current_time = ms_time / 1000.0

                time.sleep(0.25)
        except Exception as e:
            logger.error(f"Player monitor exception encountered: {e}")

    def toggle_playback(self) -> None:
        if not self.current_track_name:
            return

        if self.is_playing:
            self._player.pause()
            self.is_playing = False
        else:
            self._player.play()
            self.is_playing = True

    def stop(self) -> None:
        self._stop_event.set()
        self._player.stop()

        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=1.0)

        self.is_playing = False
        self.is_buffering = False
        self.current_track_name = None
        self.current_time = 0.0
