from tidalapi.media import Quality

DEFAULT_QUALITY = Quality.high_lossless

# (quality, menu label, footer label), lowest to highest.
AUDIO_QUALITIES: tuple[tuple[Quality, str, str], ...] = (
    (Quality.low_96k, "Low (96 kbps AAC)", "LOW"),
    (Quality.low_320k, "High (320 kbps AAC)", "HIGH"),
    (Quality.high_lossless, "Lossless (FLAC 16-bit)", "LOSSLESS"),
    (Quality.hi_res_lossless, "HiRes (FLAC up to 24-bit)", "HIRES"),
)


def quality_from_name(name: str | None) -> Quality:
    """Return the `Quality` named `name`, or the default when unknown or empty."""
    return Quality.__members__.get(name or "", DEFAULT_QUALITY)


def short_label(quality: Quality) -> str:
    return next((short for q, _, short in AUDIO_QUALITIES if q == quality), "")
