from typing import Protocol

from textual.notifications import SeverityLevel

from audio_api.player import TidalPlayer
from tidal_api.errors import TidalError


class AppWithExtended(Protocol):
    player: TidalPlayer
    kaomoji: bool
    disco: bool

    def show_status(self, text: str, is_error: bool = False) -> None: ...

    def toast(self, text: str, severity: SeverityLevel = "information") -> None: ...

    def report_error(self, err: TidalError) -> None: ...
