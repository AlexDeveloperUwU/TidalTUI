import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResumeState:
    """Where playback stopped last session."""

    track_id: int
    position: float

    @classmethod
    def load(cls, path: Path) -> "ResumeState | None":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            track_id, position = raw["track_id"], raw["position"]
            if isinstance(track_id, int) and isinstance(position, int | float):
                return cls(track_id, max(0.0, float(position)))
        except FileNotFoundError:
            pass
        except Exception as e:
            logger.warning(f"Could not load resume state: {e}")
        return None

    def save(self, path: Path) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(asdict(self)), encoding="utf-8")
        except Exception as e:
            logger.warning(f"Could not save resume state: {e}")
