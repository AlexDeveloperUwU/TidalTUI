import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_FIELDS = {"volume", "shuffle_mode", "newest_first"}


@dataclass
class UserSettings:
    volume: int = 75
    shuffle_mode: bool = False
    newest_first: bool = True

    @classmethod
    def load(cls, path: Path) -> "UserSettings":
        try:
            if path.exists():
                raw: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
                known = {k: v for k, v in raw.items() if k in _FIELDS}
                return cls(**known)  # type: ignore[arg-type]
        except Exception as e:
            logger.warning(f"Could not load user settings: {e}")
        return cls()

    def save(self, path: Path) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(asdict(self), indent=2), encoding="utf-8"
            )
        except Exception as e:
            logger.warning(f"Could not save user settings: {e}")
