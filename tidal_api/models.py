from dataclasses import dataclass


@dataclass
class CachedTrack:
    id: int
    name: str
    artist_name: str
    duration: int
    cover_id: str | None = None


@dataclass
class CachedPlaylist:
    id: str
    name: str
    num_tracks: int
    duration: int
    created_ts: float
    updated_ts: float


@dataclass
class CachedArtist:
    id: int
    name: str


@dataclass
class CachedAlbum:
    id: int
    name: str
    artist_name: str
    num_tracks: int


@dataclass
class SearchResults:
    tracks: list[CachedTrack]
    artists: list[CachedArtist]
    albums: list[CachedAlbum]
    playlists: list[CachedPlaylist]
