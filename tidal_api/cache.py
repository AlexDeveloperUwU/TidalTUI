import json
import logging
import os
import tempfile
import threading
import time
from dataclasses import asdict
from pathlib import Path

from tidal_api.models import CachedAlbum, CachedArtist, CachedPlaylist, CachedTrack

logger = logging.getLogger(__name__)


class TrackCache:
    favorites: list[CachedTrack] | None
    playlists: list[CachedPlaylist] | None
    playlist_tracks: dict[str, list[CachedTrack]]
    followed_artists: list[CachedArtist] | None
    artist_tracks: dict[int, list[CachedTrack]]
    favorite_albums: list[CachedAlbum] | None
    album_tracks: dict[int, list[CachedTrack]]

    def __init__(self, cache_file: Path) -> None:
        self._cache_file = cache_file
        self._write_lock = threading.Lock()
        self.favorites = None
        self.playlists = None
        self.playlist_tracks = {}
        self.followed_artists = None
        self.artist_tracks = {}
        self.favorite_albums = None
        self.album_tracks = {}
        self._fetched_at: dict[str, float] = {}
        self.load()

    def mark_fetched(self, key: str) -> None:
        """Record that `key` (a name used in the cache file) was just refreshed."""
        self._fetched_at[key] = time.time()

    def is_stale(self, key: str, ttl: float) -> bool:
        """True if `key` was never fetched (e.g. a cache written before TTLs) or is older than `ttl` seconds."""
        fetched = self._fetched_at.get(key)
        return fetched is None or time.time() - fetched > ttl

    @property
    def favorites_cached(self) -> bool:
        return self.favorites is not None

    @property
    def playlists_cached(self) -> bool:
        return self.playlists is not None

    @property
    def artists_cached(self) -> bool:
        return self.followed_artists is not None

    @property
    def albums_cached(self) -> bool:
        return self.favorite_albums is not None

    def load(self) -> None:
        try:
            if not self._cache_file.exists():
                return
            with open(self._cache_file, "r", encoding="utf-8") as f:
                raw: dict[str, object] = json.load(f)

            if "favorite_tracks" in raw:
                fav_raw = raw["favorite_tracks"]
                if isinstance(fav_raw, list):
                    self.favorites = [CachedTrack(**t) for t in fav_raw]

            if "user_playlists" in raw:
                pl_raw = raw["user_playlists"]
                if isinstance(pl_raw, list):
                    self.playlists = [CachedPlaylist(**p) for p in pl_raw]

            if "followed_artists" in raw:
                ar_raw = raw["followed_artists"]
                if isinstance(ar_raw, list):
                    self.followed_artists = [CachedArtist(**a) for a in ar_raw]

            if "favorite_albums" in raw:
                al_raw = raw["favorite_albums"]
                if isinstance(al_raw, list):
                    self.favorite_albums = [CachedAlbum(**a) for a in al_raw]

            fetched_raw = raw.get("_fetched_at")
            if isinstance(fetched_raw, dict):
                self._fetched_at = {str(k): float(v) for k, v in fetched_raw.items()}

            for key, items in raw.items():
                if str(key).startswith("playlist_tracks_"):
                    pid = str(key)[len("playlist_tracks_") :]
                    if isinstance(items, list):
                        self.playlist_tracks[pid] = [CachedTrack(**t) for t in items]
                elif str(key).startswith("artist_tracks_"):
                    aid = int(str(key)[len("artist_tracks_") :])
                    if isinstance(items, list):
                        self.artist_tracks[aid] = [CachedTrack(**t) for t in items]
                elif str(key).startswith("album_tracks_"):
                    alid = int(str(key)[len("album_tracks_") :])
                    if isinstance(items, list):
                        self.album_tracks[alid] = [CachedTrack(**t) for t in items]

        except Exception as e:
            logger.error(f"Failed to load disk cache: {e}")

    def _write_atomic(self, raw: dict[str, object]) -> None:
        """Write via fsynced temp file + os.replace so a crash leaves the old cache intact."""
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=self._cache_file.parent,
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp = Path(f.name)
            try:
                json.dump(raw, f)
                f.flush()
                os.fsync(f.fileno())
            except BaseException:
                f.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            os.replace(tmp, self._cache_file)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    def save(self) -> None:
        try:
            raw: dict[str, object] = {"_fetched_at": dict(self._fetched_at)}
            if self.favorites is not None:
                raw["favorite_tracks"] = [asdict(t) for t in self.favorites]
            if self.playlists is not None:
                raw["user_playlists"] = [asdict(p) for p in self.playlists]
            for pid, tracks in self.playlist_tracks.items():
                raw[f"playlist_tracks_{pid}"] = [asdict(t) for t in tracks]
            if self.followed_artists is not None:
                raw["followed_artists"] = [asdict(a) for a in self.followed_artists]
            for aid, tracks in self.artist_tracks.items():
                raw[f"artist_tracks_{aid}"] = [asdict(t) for t in tracks]
            if self.favorite_albums is not None:
                raw["favorite_albums"] = [asdict(a) for a in self.favorite_albums]
            for alid, tracks in self.album_tracks.items():
                raw[f"album_tracks_{alid}"] = [asdict(t) for t in tracks]
            self._cache_file.parent.mkdir(parents=True, exist_ok=True)
            with self._write_lock:
                self._write_atomic(raw)
        except Exception as e:
            logger.error(f"Failed to save disk cache: {e}")
