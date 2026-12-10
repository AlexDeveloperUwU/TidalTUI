import unicodedata

_TRACK_TITLE_MAX = 35
_TRACK_ARTIST_MAX = 28
_TRACK_ALBUM_MAX = 30


def faced(app: object, text: str, face: str) -> str:
    """`text` followed by `face` when the kaomoji easter egg is on."""
    return f"{text} {face}" if getattr(app, "kaomoji", False) else text


def normalize_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def trunc(text: str, max_len: int) -> str:
    text = normalize_text(text)
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def format_duration(seconds: int) -> str:
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"
