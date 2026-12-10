import threading
import time

from tidal_api.errors import TidalError
from tidal_api.provider import TidalDataProvider

_TTL_SECONDS = 300.0  # Tidal stream URLs expire, so a prefetched one is short-lived


class StreamUrlResolver:
    """Resolves stream URLs, keeping one prefetched URL so the next skip does not stall."""

    def __init__(self, provider: TidalDataProvider) -> None:
        self._provider = provider
        self._lock = threading.Lock()
        self._prefetched: tuple[int, str, float] | None = None
        self._epoch = 0

    def resolve(self, track_id: int) -> str:
        """Raises `TidalError` if the stream cannot be resolved."""
        with self._lock:
            cached, self._prefetched = self._prefetched, None
        if (
            cached
            and cached[0] == track_id
            and time.monotonic() - cached[2] < _TTL_SECONDS
        ):
            return cached[1]
        return self._provider.get_track_stream_url(track_id)

    def invalidate(self) -> None:
        """Drop the prefetched URL and any prefetch in flight (e.g. after a quality change)."""
        with self._lock:
            self._prefetched = None
            self._epoch += 1

    def prefetch(self, track_id: int) -> None:
        """Blocking network call; run it off the UI thread."""
        with self._lock:
            epoch = self._epoch
        try:
            url = self._provider.get_track_stream_url(track_id)
        except TidalError:
            return  # a failed prefetch only costs the skip its head start
        with self._lock:
            if epoch == self._epoch:
                self._prefetched = (track_id, url, time.monotonic())
