import random

from tidal_api.models import CachedTrack


class PlayQueue:
    """The tracks being played and the position in them; knows nothing about audio or UI."""

    def __init__(self) -> None:
        self.tracks: list[CachedTrack] = []
        self.index = -1
        self.shuffle = False
        self._next_index: int | None = None

    @property
    def current(self) -> CachedTrack | None:
        if 0 <= self.index < len(self.tracks):
            return self.tracks[self.index]
        return None

    def load(self, tracks: list[CachedTrack], track_id: int) -> bool:
        """Make `tracks` the queue positioned at `track_id`; False if it is not in them."""
        for i, track in enumerate(tracks):
            if track.id == track_id:
                self.tracks = tracks
                self.index = i
                self._next_index = None
                return True
        return False

    def set_shuffle(self, enabled: bool) -> None:
        self.shuffle = enabled
        self._next_index = None

    def peek_next(self) -> CachedTrack | None:
        """The track `advance` will return, stable across calls until it is consumed."""
        if not self.tracks:
            return None
        if self._next_index is None:
            if self.shuffle:
                self._next_index = random.randrange(len(self.tracks))
            elif self.index < len(self.tracks) - 1:
                self._next_index = self.index + 1
            else:
                return None
        return self.tracks[self._next_index]

    def advance(self) -> CachedTrack | None:
        """Move to the next track; None (and no move) at the end of a non-shuffled queue."""
        if self.peek_next() is None:
            return None
        assert self._next_index is not None
        self.index = self._next_index
        self._next_index = None
        return self.tracks[self.index]

    def previous(self) -> CachedTrack | None:
        if self.index <= 0:
            return None
        self.index -= 1
        self._next_index = None
        return self.tracks[self.index]
