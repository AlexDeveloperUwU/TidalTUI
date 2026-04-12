from typing import Protocol

from audio_api.player import TidalPlayer


class AppWithExtended(Protocol):
    player: TidalPlayer

    def show_status(self, text: str, is_error: bool = False) -> None: ...
