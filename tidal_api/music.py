import base64
import json
import logging
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, cast

from tidalapi.types import ItemOrder, OrderDirection

from tidal_api.session import TidalSessionManager

logger = logging.getLogger(__name__)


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


def _track_to_cached(t: Any) -> CachedTrack:
    return CachedTrack(
        id=int(getattr(t, "id", 0)),
        name=str(getattr(t, "name", "")),
        artist_name=str(getattr(getattr(t, "artist", None), "name", "")),
        duration=int(getattr(t, "duration", 0)),
    )


class TidalDataProvider:
    session_manager: TidalSessionManager
    _favorites: list[CachedTrack] | None
    _playlists: list[CachedPlaylist] | None
    _playlist_tracks: dict[str, list[CachedTrack]]

    def __init__(
        self,
        session_manager: TidalSessionManager,
        data_dir: Path | None = None,
    ) -> None:
        self.session_manager = session_manager
        self._favorites = None
        self._playlists = None
        self._playlist_tracks = {}
        self._cache_file = (data_dir or Path("app_data")) / "music_cache.json"
        self._load_cache_from_disk()

    @property
    def playlists_cached(self) -> bool:
        return self._playlists is not None

    @property
    def favorites_cached(self) -> bool:
        return self._favorites is not None

    def _load_cache_from_disk(self) -> None:
        try:
            if not self._cache_file.exists():
                return
            with open(self._cache_file, "r", encoding="utf-8") as f:
                raw: dict[str, Any] = json.load(f)

            if "favorite_tracks" in raw:
                self._favorites = [CachedTrack(**t) for t in raw["favorite_tracks"]]

            if "user_playlists" in raw:
                self._playlists = [CachedPlaylist(**p) for p in raw["user_playlists"]]

            for key, items in raw.items():
                if str(key).startswith("playlist_tracks_"):
                    pid = str(key)[len("playlist_tracks_") :]
                    self._playlist_tracks[pid] = [CachedTrack(**t) for t in items]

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
            self._cache_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self._cache_file, "w", encoding="utf-8") as f:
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
        user = self._get_logged_in_user()
        raw = list(
            user.favorites.tracks_paginated(
                order=ItemOrder.Date,
                order_direction=OrderDirection.Descending,
            )
        )
        result = [_track_to_cached(t) for t in raw]
        self._favorites = result
        self._save_cache_to_disk()
        return result

    def _fetch_and_store_playlists(self) -> list[CachedPlaylist]:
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
        session = self.session_manager.get_session()
        playlist = session.playlist(playlist_id)
        raw = list(
            playlist.tracks_paginated(
                order=ItemOrder.Date,
                order_direction=OrderDirection.Descending,
            )
        )
        result = [_track_to_cached(t) for t in raw]
        self._playlist_tracks[playlist_id] = result
        self._save_cache_to_disk()
        return result

    def refresh_core_library(self) -> None:
        try:
            _ = self._fetch_and_store_favorites()
            _ = self._fetch_and_store_playlists()
        except Exception as e:
            logger.error(f"Core refresh failed: {e}")

    def refresh_all_playlist_tracks(self) -> None:
        if not self._playlists:
            return
        all_playlist_ids = [p.id for p in self._playlists]
        for pid in all_playlist_ids:
            try:
                _ = self._fetch_and_store_playlist_tracks(pid)
            except Exception as e:
                logger.error(f"Track refresh failed for playlist {pid}: {e}")

    def refresh_all_caches(self) -> None:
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

    def get_cached_track(self, track_id: int) -> CachedTrack | None:
        if self._favorites:
            for t in self._favorites:
                if t.id == track_id:
                    return t
        for tracks in self._playlist_tracks.values():
            for t in tracks:
                if t.id == track_id:
                    return t
        return None

    def get_track_stream_url(self, track_id: int) -> str | None:
        try:
            session = self.session_manager.get_session()
            track = session.track(track_id)  # type: ignore[arg-type]

            get_url_func = getattr(track, "get_url", None)
            if callable(get_url_func):
                url = cast(str | None, get_url_func())
                if url:
                    return url

            get_stream_func = getattr(track, "get_stream_url", None)
            if callable(get_stream_func):
                url = cast(str | None, get_stream_func())
                if url:
                    return url

            get_playback_info_func = getattr(track, "get_playback_info", None)
            if callable(get_playback_info_func):
                info = get_playback_info_func()

                urls = getattr(info, "urls", None)
                if urls:
                    return urls[0]

                url = getattr(info, "url", None)
                if url:
                    return url

                manifest = getattr(info, "manifest", None)
                if manifest:
                    mime = getattr(info, "manifest_mime_type", "")
                    if "vnd.tidal.bts" in mime:
                        decoded = base64.b64decode(manifest).decode("utf-8")
                        manifest_data = json.loads(decoded)
                        urls = manifest_data.get("urls")
                        if urls:
                            return urls[0]
                    elif "dash+xml" in mime:
                        root = ET.fromstring(manifest)
                        for el in root.iter():
                            if el.tag.endswith("BaseURL") and el.text:
                                return el.text

            return None
        except Exception as e:
            logger.error(
                f"Failed to extract stream URL for track {track_id}: {e}", exc_info=True
            )
            return None
