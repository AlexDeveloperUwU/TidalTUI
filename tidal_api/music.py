import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from tidalapi.types import ItemOrder, OrderDirection

from tidal_api.session import TidalSessionManager

logger = logging.getLogger(__name__)

CACHE_FILE = Path("app_data/music_cache.json")


@dataclass
class CachedTrack:
    id: int
    name: str
    artist_name: str
    duration: int


@dataclass
class CachedPlaylist:
    id: str
    name: str
    num_tracks: int
    duration: int
    created_ts: float
    updated_ts: float


class TidalDataProvider:
    session_manager: TidalSessionManager
    _favorites: list[CachedTrack] | None
    _playlists: list[CachedPlaylist] | None
    _playlist_tracks: dict[str, list[CachedTrack]]

    def __init__(self, session_manager: TidalSessionManager) -> None:
        self.session_manager = session_manager
        self._favorites = None
        self._playlists = None
        self._playlist_tracks = {}
        self._load_cache_from_disk()

    def _load_cache_from_disk(self) -> None:
        try:
            if not CACHE_FILE.exists():
                return
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                raw: dict[str, Any] = json.load(f)

            if "favorite_tracks" in raw:
                self._favorites = [CachedTrack(**t) for t in raw["favorite_tracks"]]
                logger.info(f"Disk cache: loaded {len(self._favorites)} favorites.")

            if "user_playlists" in raw:
                self._playlists = [CachedPlaylist(**p) for p in raw["user_playlists"]]
                logger.info(f"Disk cache: loaded {len(self._playlists)} playlists.")

            for key, items in raw.items():
                if str(key).startswith("playlist_tracks_"):
                    pid = str(key)[len("playlist_tracks_") :]
                    self._playlist_tracks[pid] = [CachedTrack(**t) for t in items]

            logger.info(
                f"Disk cache: loaded tracks for {len(self._playlist_tracks)} playlists."
            )
        except Exception as e:
            logger.error(f"Failed to load disk cache: {e}")

    def _save_cache_to_disk(self) -> None:
        try:
            raw: dict[str, Any] = {}
            if self._favorites is not None:
                raw["favorite_tracks"] = [asdict(t) for t in self._favorites]
            if self._playlists is not None:
                raw["user_playlists"] = [asdict(p) for p in self._playlists]
            for pid, tracks in self._playlist_tracks.items():
                raw[f"playlist_tracks_{pid}"] = [asdict(t) for t in tracks]
            CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(raw, f)
        except Exception as e:
            logger.error(f"Failed to save disk cache: {e}")

    def _get_logged_in_user(self) -> Any:
        from tidalapi.user import LoggedInUser

        session = self.session_manager.get_session()
        if not isinstance(session.user, LoggedInUser):
            raise TypeError("User is not fully authenticated.")
        return session.user

    def _fetch_and_store_favorites(self) -> list[CachedTrack]:
        logger.info("Fetching favorite tracks from API.")
        user = self._get_logged_in_user()
        raw = list(
            user.favorites.tracks_paginated(
                order=ItemOrder.Date,
                order_direction=OrderDirection.Descending,
            )
        )
        result: list[CachedTrack] = [
            CachedTrack(
                id=int(getattr(t, "id", 0)),
                name=str(getattr(t, "name", "")),
                artist_name=str(getattr(getattr(t, "artist", None), "name", "")),
                duration=int(getattr(t, "duration", 0)),
            )
            for t in raw
        ]
        self._favorites = result
        self._save_cache_to_disk()
        return result

    def _fetch_and_store_playlists(self) -> list[CachedPlaylist]:
        logger.info("Fetching user playlists from API.")
        user = self._get_logged_in_user()
        raw = user.playlists()
        result: list[CachedPlaylist] = [
            CachedPlaylist(
                id=str(getattr(p, "id", "")),
                name=str(getattr(p, "name", "")),
                num_tracks=int(getattr(p, "num_tracks", 0)),
                duration=int(getattr(p, "duration", 0)),
                created_ts=float(
                    p.created.timestamp() if getattr(p, "created", None) else 0.0
                ),
                updated_ts=float(
                    p.last_updated.timestamp()
                    if getattr(p, "last_updated", None)
                    else 0.0
                ),
            )
            for p in raw
        ]
        self._playlists = result
        self._save_cache_to_disk()
        return result

    def _fetch_and_store_playlist_tracks(self, playlist_id: str) -> list[CachedTrack]:
        logger.info(f"Fetching tracks for playlist {playlist_id} from API.")
        session = self.session_manager.get_session()
        playlist = session.playlist(playlist_id)
        raw = list(
            playlist.tracks_paginated(
                order=ItemOrder.Date,
                order_direction=OrderDirection.Descending,
            )
        )
        result: list[CachedTrack] = [
            CachedTrack(
                id=int(getattr(t, "id", 0)),
                name=str(getattr(t, "name", "")),
                artist_name=str(getattr(getattr(t, "artist", None), "name", "")),
                duration=int(getattr(t, "duration", 0)),
            )
            for t in raw
        ]
        self._playlist_tracks[playlist_id] = result
        self._save_cache_to_disk()
        return result

    def refresh_core_library(self) -> None:
        """Fetches only definitions to rapidly unblock the UI."""
        logger.info("Refreshing core library (favorites + playlists)...")
        try:
            _ = self._fetch_and_store_favorites()
        except Exception as e:
            logger.error(f"Core refresh failed (favorites): {e}")

        try:
            _ = self._fetch_and_store_playlists()
        except Exception as e:
            logger.error(f"Core refresh failed (playlists): {e}")

    def refresh_all_playlist_tracks(self) -> None:
        """Iterates silently via background loop."""
        logger.info("Refreshing all playlist tracks...")
        if not self._playlists:
            return

        all_playlist_ids = [p.id for p in self._playlists]
        for pid in all_playlist_ids:
            try:
                _ = self._fetch_and_store_playlist_tracks(pid)
            except Exception as e:
                logger.error(f"Track refresh failed for playlist {pid}: {e}")

        logger.info("Deep background sync complete.")

    def refresh_all_caches(self) -> None:
        """Maintains signature parity for backward compat."""
        self.refresh_core_library()
        self.refresh_all_playlist_tracks()

    def get_favorite_tracks(self, newest_first: bool = True) -> list[CachedTrack]:
        if self._favorites is None:
            self._favorites = self._fetch_and_store_favorites()
        tracks = self._favorites
        return tracks if newest_first else list(reversed(tracks))

    def get_user_playlists(self, newest_first: bool = True) -> list[CachedPlaylist]:
        if self._playlists is None:
            self._playlists = self._fetch_and_store_playlists()
        playlists = self._playlists
        return sorted(
            playlists,
            key=lambda p: max(p.created_ts, p.updated_ts),
            reverse=newest_first,
        )

    def get_playlist_tracks(
        self, playlist_id: str, newest_first: bool = True
    ) -> list[CachedTrack]:
        if playlist_id not in self._playlist_tracks:
            self._playlist_tracks[playlist_id] = self._fetch_and_store_playlist_tracks(
                playlist_id
            )
        tracks = self._playlist_tracks[playlist_id]
        return tracks if newest_first else list(reversed(tracks))
