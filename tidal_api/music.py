import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional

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
    def __init__(self, session_manager: TidalSessionManager):
        self.session_manager = session_manager
        self._favorites: Optional[List[CachedTrack]] = None
        self._playlists: Optional[List[CachedPlaylist]] = None
        self._playlist_tracks: Dict[str, List[CachedTrack]] = {}
        self._load_cache_from_disk()

    # ------------------------------------------------------------------
    # Disk persistence
    # ------------------------------------------------------------------

    def _load_cache_from_disk(self) -> None:
        try:
            if not CACHE_FILE.exists():
                return
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if "favorite_tracks" in raw:
                self._favorites = [CachedTrack(**t) for t in raw["favorite_tracks"]]
                logger.info(f"Disk cache: loaded {len(self._favorites)} favorites.")
            if "user_playlists" in raw:
                self._playlists = [CachedPlaylist(**p) for p in raw["user_playlists"]]
                logger.info(f"Disk cache: loaded {len(self._playlists)} playlists.")
            for key, items in raw.items():
                if key.startswith("playlist_tracks_"):
                    pid = key[len("playlist_tracks_") :]
                    self._playlist_tracks[pid] = [CachedTrack(**t) for t in items]
            logger.info(
                f"Disk cache: loaded tracks for {len(self._playlist_tracks)} playlists."
            )
        except Exception as e:
            logger.error(f"Failed to load disk cache: {e}")

    def _save_cache_to_disk(self) -> None:
        try:
            raw: dict = {}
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

    # ------------------------------------------------------------------
    # Internal fetchers
    # ------------------------------------------------------------------

    def _get_logged_in_user(self):
        from tidalapi.user import LoggedInUser

        session = self.session_manager.get_session()
        if not isinstance(session.user, LoggedInUser):
            raise TypeError("User is not fully authenticated.")
        return session.user

    def _fetch_and_store_favorites(self) -> List[CachedTrack]:
        logger.info("Fetching favorite tracks from API.")
        user = self._get_logged_in_user()
        raw = list(
            user.favorites.tracks_paginated(
                order=ItemOrder.Date,
                order_direction=OrderDirection.Descending,
            )
        )
        result: List[CachedTrack] = [
            CachedTrack(
                id=int(t.id) if t.id is not None else 0,
                name=t.name or "",
                artist_name=getattr(getattr(t, "artist", None), "name", None) or "",
                duration=int(t.duration) if t.duration is not None else 0,
            )
            for t in raw
        ]
        self._favorites = result
        self._save_cache_to_disk()
        return result

    def _fetch_and_store_playlists(self) -> List[CachedPlaylist]:
        logger.info("Fetching user playlists from API.")
        user = self._get_logged_in_user()
        raw = user.playlists()
        result: List[CachedPlaylist] = [
            CachedPlaylist(
                id=str(p.id) if p.id is not None else "",
                name=p.name or "",
                num_tracks=int(p.num_tracks) if p.num_tracks is not None else 0,
                duration=int(p.duration) if p.duration is not None else 0,
                created_ts=p.created.timestamp() if p.created else 0.0,
                updated_ts=p.last_updated.timestamp() if p.last_updated else 0.0,
            )
            for p in raw
        ]
        self._playlists = result
        self._save_cache_to_disk()
        return result

    def _fetch_and_store_playlist_tracks(self, playlist_id: str) -> List[CachedTrack]:
        logger.info(f"Fetching tracks for playlist {playlist_id} from API.")
        session = self.session_manager.get_session()
        playlist = session.playlist(playlist_id)
        raw = list(
            playlist.tracks_paginated(
                order=ItemOrder.Date,
                order_direction=OrderDirection.Descending,
            )
        )
        result: List[CachedTrack] = [
            CachedTrack(
                id=int(t.id) if t.id is not None else 0,
                name=t.name or "",
                artist_name=getattr(getattr(t, "artist", None), "name", None) or "",
                duration=int(t.duration) if t.duration is not None else 0,
            )
            for t in raw
        ]
        self._playlist_tracks[playlist_id] = result
        self._save_cache_to_disk()
        return result

    # ------------------------------------------------------------------
    # Background refresh
    # ------------------------------------------------------------------

    def refresh_all_caches(self) -> None:
        """
        Eagerly refresh everything so the UI is always instant:
          1. Favorites
          2. Playlist list
          3. Tracks for every playlist (including ones not yet opened)

        Each step saves to disk independently, so a partial refresh is
        still useful if the app is closed mid-way.
        """
        logger.info("Background cache refresh started.")

        # Step 1 — favorites
        try:
            self._fetch_and_store_favorites()
        except Exception as e:
            logger.error(f"Background refresh failed (favorites): {e}")

        # Step 2 — playlist list; collect all IDs even if some already cached
        try:
            playlists = self._fetch_and_store_playlists()
            all_playlist_ids = [p.id for p in playlists]
        except Exception as e:
            logger.error(f"Background refresh failed (playlists): {e}")
            # Fall back to whatever IDs we already have cached
            all_playlist_ids = list(self._playlist_tracks.keys())

        # Step 3 — tracks for every playlist (not just previously opened ones)
        for pid in all_playlist_ids:
            try:
                self._fetch_and_store_playlist_tracks(pid)
            except Exception as e:
                logger.error(f"Background refresh failed for playlist {pid}: {e}")

        logger.info(
            f"Background cache refresh complete. "
            f"Playlists: {len(all_playlist_ids)}, "
            f"Playlist track sets: {len(self._playlist_tracks)}."
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_favorite_tracks(self, newest_first: bool = True) -> List[CachedTrack]:
        if self._favorites is None:
            self._favorites = self._fetch_and_store_favorites()
        tracks = self._favorites
        return tracks if newest_first else list(reversed(tracks))

    def get_user_playlists(self, newest_first: bool = True) -> List[CachedPlaylist]:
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
    ) -> List[CachedTrack]:
        if playlist_id not in self._playlist_tracks:
            self._playlist_tracks[playlist_id] = self._fetch_and_store_playlist_tracks(
                playlist_id
            )
        tracks = self._playlist_tracks[playlist_id]
        return tracks if newest_first else list(reversed(tracks))
