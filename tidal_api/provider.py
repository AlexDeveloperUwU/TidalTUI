import base64
import json
import logging
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from tidalapi.album import Album
from tidalapi.artist import Artist
from tidalapi.media import Quality, Track
from tidalapi.playlist import Playlist
from tidalapi.types import AlbumOrder, ItemOrder, OrderDirection

from tidal_api.cache import TrackCache
from tidal_api.errors import (
    NetworkError,
    SessionExpiredError,
    TrackUnavailableError,
    classify,
)
from tidal_api.models import (
    CachedAlbum,
    CachedArtist,
    CachedPlaylist,
    CachedTrack,
    SearchResults,
)
from tidal_api.quality import AUDIO_QUALITIES
from tidal_api.session import TidalSessionManager

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 6 * 60 * 60

_FAVORITES = "favorite_tracks"
_PLAYLISTS = "user_playlists"
_ARTISTS = "followed_artists"
_ALBUMS = "favorite_albums"


def _year(obj: Any) -> int | None:
    """Year the item was added to Tidal, falling back to its release date."""
    date = (
        getattr(obj, "tidal_release_date", None)
        or getattr(obj, "stream_start_date", None)
        or getattr(obj, "release_date", None)
    )
    return date.year if date else None


def _track_to_cached(t: Any) -> CachedTrack:
    return CachedTrack(
        id=int(getattr(t, "id", 0)),
        name=str(getattr(t, "name", "")),
        artist_name=str(getattr(getattr(t, "artist", None), "name", "")),
        duration=int(getattr(t, "duration", 0)),
        cover_id=getattr(getattr(t, "album", None), "cover", None) or None,
        album_name=str(getattr(getattr(t, "album", None), "name", "") or ""),
        year=_year(t),
        bpm=int(getattr(t, "bpm", 0) or 0) or None,
    )


def _playlist_to_cached(p: Any) -> CachedPlaylist:
    return CachedPlaylist(
        id=str(getattr(p, "id", "")),
        name=str(getattr(p, "name", "")),
        num_tracks=int(getattr(p, "num_tracks", 0)),
        duration=int(getattr(p, "duration", 0)),
        created_ts=float(p.created.timestamp() if getattr(p, "created", None) else 0.0),
        updated_ts=float(
            p.last_updated.timestamp() if getattr(p, "last_updated", None) else 0.0
        ),
    )


def _artist_to_cached(a: Any) -> CachedArtist:
    return CachedArtist(id=int(getattr(a, "id", 0)), name=str(getattr(a, "name", "")))


def _album_to_cached(a: Any) -> CachedAlbum:
    return CachedAlbum(
        id=int(getattr(a, "id", 0)),
        name=str(getattr(a, "name", "")),
        artist_name=str(getattr(getattr(a, "artist", None), "name", "")),
        num_tracks=int(getattr(a, "num_tracks", 0) or 0),
        year=_year(a),
    )


class TidalDataProvider:
    session_manager: TidalSessionManager

    def __init__(
        self,
        session_manager: TidalSessionManager,
        data_dir: Path | None = None,
    ) -> None:
        self.session_manager = session_manager
        cache_file = (data_dir or Path("app_data")) / "music_cache.json"
        self._cache = TrackCache(cache_file)
        self._search_tracks: dict[int, CachedTrack] = {}

    def get_username(self) -> str | None:
        return self.session_manager.get_username()

    @property
    def audio_quality(self) -> Quality:
        return self.session_manager.quality

    def set_audio_quality(self, quality: Quality) -> None:
        self.session_manager.set_quality(quality)

    @property
    def playlists_cached(self) -> bool:
        return self._cache.playlists_cached

    @property
    def favorites_cached(self) -> bool:
        return self._cache.favorites_cached

    @property
    def artists_cached(self) -> bool:
        return self._cache.artists_cached

    @property
    def albums_cached(self) -> bool:
        return self._cache.albums_cached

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
        self._cache.favorites = result
        self._cache.mark_fetched(_FAVORITES)
        self._cache.save()
        return result

    def _fetch_and_store_playlists(self) -> list[CachedPlaylist]:
        user = self._get_logged_in_user()
        raw = user.playlists()
        result = [_playlist_to_cached(p) for p in raw]
        self._cache.playlists = result
        self._cache.mark_fetched(_PLAYLISTS)
        self._cache.save()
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
        self._cache.playlist_tracks[playlist_id] = result
        self._cache.mark_fetched(f"playlist_tracks_{playlist_id}")
        self._cache.save()
        return result

    def _fetch_and_store_followed_artists(self) -> list[CachedArtist]:
        user = self._get_logged_in_user()
        raw = list(user.favorites.artists_paginated())
        result = [_artist_to_cached(a) for a in raw]
        self._cache.followed_artists = result
        self._cache.mark_fetched(_ARTISTS)
        self._cache.save()
        return result

    def _fetch_and_store_artist_tracks(self, artist_id: int) -> list[CachedTrack]:
        session = self.session_manager.get_session()
        artist = session.artist(artist_id)
        raw = list(artist.get_top_tracks())
        result = [_track_to_cached(t) for t in raw]
        self._cache.artist_tracks[artist_id] = result
        self._cache.mark_fetched(f"artist_tracks_{artist_id}")
        self._cache.save()
        return result

    def _fetch_and_store_favorite_albums(self) -> list[CachedAlbum]:
        user = self._get_logged_in_user()
        raw = list(
            user.favorites.albums_paginated(
                order=AlbumOrder.DateAdded,
                order_direction=OrderDirection.Descending,
            )
        )
        result = [_album_to_cached(a) for a in raw]
        self._cache.favorite_albums = result
        self._cache.mark_fetched(_ALBUMS)
        self._cache.save()
        return result

    def _fetch_and_store_album_tracks(self, album_id: int) -> list[CachedTrack]:
        session = self.session_manager.get_session()
        raw = list(session.album(album_id).tracks())
        result = [_track_to_cached(t) for t in raw]
        self._cache.album_tracks[album_id] = result
        self._cache.mark_fetched(f"album_tracks_{album_id}")
        self._cache.save()
        return result

    def _refresh_if_due(
        self, key: str, fetch: Callable[[], object], force: bool
    ) -> None:
        if force or self._cache.is_stale(key, CACHE_TTL_SECONDS):
            fetch()

    def refresh_core_library(self, force: bool = False) -> None:
        """Re-fetch favorites, playlists, artists and albums that are older than the TTL (all if `force`).

        Raises `TidalError` so the caller can tell the user.
        """
        try:
            for key, fetch in (
                (_FAVORITES, self._fetch_and_store_favorites),
                (_PLAYLISTS, self._fetch_and_store_playlists),
                (_ARTISTS, self._fetch_and_store_followed_artists),
                (_ALBUMS, self._fetch_and_store_favorite_albums),
            ):
                self._refresh_if_due(key, fetch, force)
        except Exception as e:
            raise classify(e) from e

    def refresh_all_playlist_tracks(self, force: bool = False) -> None:
        """Like `refresh_core_library` for playlist contents; one bad playlist does not abort the rest."""
        if not self._cache.playlists:
            return
        all_playlist_ids = [p.id for p in self._cache.playlists]
        for pid in all_playlist_ids:
            try:
                self._refresh_if_due(
                    f"playlist_tracks_{pid}",
                    lambda pid=pid: self._fetch_and_store_playlist_tracks(pid),
                    force,
                )
            except Exception as e:
                err = classify(e)
                if isinstance(err, (NetworkError, SessionExpiredError)):
                    raise err from e
                logger.error(f"Track refresh failed for playlist {pid}: {e}")

    def refresh_all_artist_tracks(self) -> None:
        if not self._cache.followed_artists:
            return
        for artist in self._cache.followed_artists:
            try:
                _ = self._fetch_and_store_artist_tracks(artist.id)
            except Exception as e:
                logger.error(f"Track refresh failed for artist {artist.id}: {e}")

    def refresh_all_caches(self) -> None:
        self.refresh_core_library()
        self.refresh_all_playlist_tracks()
        self.refresh_all_artist_tracks()

    def get_favorite_tracks(self, newest_first: bool = True) -> list[CachedTrack]:
        if self._cache.favorites is None:
            self._cache.favorites = self._fetch_and_store_favorites()
        tracks = self._cache.favorites
        return tracks if newest_first else list(reversed(tracks))

    def get_user_playlists(self, newest_first: bool = True) -> list[CachedPlaylist]:
        if self._cache.playlists is None:
            self._cache.playlists = self._fetch_and_store_playlists()
        playlists = self._cache.playlists
        return sorted(
            playlists,
            key=lambda p: max(p.created_ts, p.updated_ts),
            reverse=newest_first,
        )

    def get_followed_artists(self) -> list[CachedArtist]:
        if self._cache.followed_artists is None:
            self._cache.followed_artists = self._fetch_and_store_followed_artists()
        return self._cache.followed_artists

    def get_artist_tracks(
        self, artist_id: int, force: bool = False
    ) -> list[CachedTrack]:
        if force or artist_id not in self._cache.artist_tracks:
            self._cache.artist_tracks[artist_id] = self._fetch_and_store_artist_tracks(
                artist_id
            )
        return self._cache.artist_tracks[artist_id]

    def get_favorite_albums(self) -> list[CachedAlbum]:
        if self._cache.favorite_albums is None:
            self._cache.favorite_albums = self._fetch_and_store_favorite_albums()
        return self._cache.favorite_albums

    def get_album_tracks(self, album_id: int, force: bool = False) -> list[CachedTrack]:
        if force or album_id not in self._cache.album_tracks:
            self._cache.album_tracks[album_id] = self._fetch_and_store_album_tracks(
                album_id
            )
        return self._cache.album_tracks[album_id]

    def search(self, query: str, limit: int = 20) -> SearchResults:
        """Queries Tidal; track hits are remembered so they stay playable via `get_cached_track`."""
        session = self.session_manager.get_session()
        raw = session.search(
            query, models=[Track, Artist, Album, Playlist], limit=limit
        )
        tracks = [_track_to_cached(t) for t in raw["tracks"]]
        self._search_tracks.update({t.id: t for t in tracks})
        return SearchResults(
            tracks=tracks,
            artists=[_artist_to_cached(a) for a in raw["artists"]],
            albums=[_album_to_cached(a) for a in raw["albums"]],
            playlists=[_playlist_to_cached(p) for p in raw["playlists"]],
        )

    def get_playlist_tracks(
        self, playlist_id: str, newest_first: bool = True
    ) -> list[CachedTrack]:
        if playlist_id not in self._cache.playlist_tracks:
            self._cache.playlist_tracks[playlist_id] = (
                self._fetch_and_store_playlist_tracks(playlist_id)
            )
        tracks = self._cache.playlist_tracks[playlist_id]
        return tracks if newest_first else list(reversed(tracks))

    def get_cached_track(self, track_id: int) -> CachedTrack | None:
        if self._cache.favorites:
            for t in self._cache.favorites:
                if t.id == track_id:
                    return t
        for tracks in self._cache.playlist_tracks.values():
            for t in tracks:
                if t.id == track_id:
                    return t
        for tracks in self._cache.artist_tracks.values():
            for t in tracks:
                if t.id == track_id:
                    return t
        for tracks in self._cache.album_tracks.values():
            for t in tracks:
                if t.id == track_id:
                    return t
        return self._search_tracks.get(track_id)

    def get_track_stream_url(self, track_id: int) -> str:
        """Resolve a playable URL; raises `TidalError` (e.g. `TrackUnavailableError`) on failure."""
        while True:
            try:
                url = self._extract_stream_url(track_id)
                break
            except Exception as e:
                logger.exception(f"Failed to extract stream URL for track {track_id}")
                err = classify(e)
                # A 401 on the stream endpoint on a valid session is a quality
                # refusal: step down and retry. Only a rejected session means re-login.
                if not (
                    isinstance(err, SessionExpiredError)
                    and self.session_manager.check_session_valid()
                ):
                    raise err from e
                qualities = [q for q, _, _ in AUDIO_QUALITIES]
                i = qualities.index(self.audio_quality)
                if i == 0:
                    raise TrackUnavailableError("Stream refused (401).") from e
                logger.warning(f"Quality refused; falling back to {qualities[i - 1]}")
                self.set_audio_quality(qualities[i - 1])
        if not url:
            raise TrackUnavailableError()
        return url

    def _extract_stream_url(self, track_id: int) -> str | None:
        session = self.session_manager.get_session()
        track = session.track(track_id)  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]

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
