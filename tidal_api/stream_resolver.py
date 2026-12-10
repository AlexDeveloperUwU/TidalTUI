import threading
import time

from tidal_api.provider import TidalDataProvider

_TTL_SECONDS = 300.0  # Tidal stream URLs expire, so a prefetched one is short-lived


class StreamUrlResolver:
    """Resolves stream URLs, keeping one prefetched URL so the next skip does not stall."""

    def __init__(self, provider: TidalDataProvider) -> None:
        self._provider = provider
        self._lock = threading.Lock()
        self._prefetched: tuple[int, str, float] | None = None

    def resolve(self, track_id: int) -> str | None:
        with self._lock:
            cached, self._prefetched = self._prefetched, None
        if (
            cached
            and cached[0] == track_id
            and time.monotonic() - cached[2] < _TTL_SECONDS
        ):
            return cached[1]
        return self._provider.get_track_stream_url(track_id)

    def prefetch(self, track_id: int) -> None:
        """Blocking network call; run it off the UI thread."""
        url = self._provider.get_track_stream_url(track_id)
        if url:
            with self._lock:
                self._prefetched = (track_id, url, time.monotonic())
