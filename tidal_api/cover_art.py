import logging
import os
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

_IMAGE_URL = "https://resources.tidal.com/images/{path}/160x160.jpg"
_TIMEOUT_SECONDS = 10


class CoverArtStore:
    """Downloads album covers once and keeps them on disk."""

    def __init__(self, cache_dir: Path) -> None:
        self._dir = cache_dir

    def get(self, cover_id: str) -> Path | None:
        """Blocking network call; run it off the UI thread. Returns None on any failure."""
        target = self._dir / f"{cover_id}.jpg"
        if target.exists():
            return target
        tmp = target.with_suffix(".tmp")
        try:
            response = requests.get(
                _IMAGE_URL.format(path=cover_id.replace("-", "/")),
                timeout=_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            self._dir.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(response.content)
            os.replace(tmp, target)
        except (requests.RequestException, OSError) as e:
            logger.warning(f"Cover art unavailable for {cover_id}: {e}")
            tmp.unlink(missing_ok=True)
            return None
        return target
