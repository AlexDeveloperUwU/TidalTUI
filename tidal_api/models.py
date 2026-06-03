from dataclasses import dataclass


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


@dataclass
class CachedArtist:
    id: int
    name: str
