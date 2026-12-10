import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

from tidalapi.media import Quality

logger = logging.getLogger(__name__)


@dataclass
class UserSettings:
    volume: int = 75
    shuffle_mode: bool = False
    newest_first: bool = True
    output_device: str | None = None
    audio_quality: str | None = None
    kaomoji: bool = False

    @classmethod
    def load(cls, path: Path) -> "UserSettings":
        try:
            if path.exists():
                raw = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    return cls()
                defaults = cls()
                vol = raw.get("volume")
                shuffle = raw.get("shuffle_mode")
                newest = raw.get("newest_first")
                device = raw.get("output_device")
                quality = raw.get("audio_quality")
                kaomoji = raw.get("kaomoji")
                return cls(
                    kaomoji=kaomoji if isinstance(kaomoji, bool) else defaults.kaomoji,
                    volume=int(vol) if isinstance(vol, int) else defaults.volume,
                    shuffle_mode=bool(shuffle)
                    if isinstance(shuffle, bool)
                    else defaults.shuffle_mode,
                    newest_first=bool(newest)
                    if isinstance(newest, bool)
                    else defaults.newest_first,
                    output_device=str(device) if isinstance(device, str) else None,
                    audio_quality=quality if quality in Quality.__members__ else None,
                )
        except Exception as e:
            logger.warning(f"Could not load user settings: {e}")
        return cls()

    def save(self, path: Path) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        except Exception as e:
            logger.warning(f"Could not save user settings: {e}")
