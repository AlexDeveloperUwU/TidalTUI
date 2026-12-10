import logging
import logging.handlers
import os
from pathlib import Path
from typing import ClassVar, override

from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Container
from textual.css.query import NoMatches
from textual.message import Message
from textual.notifications import SeverityLevel
from textual.timer import Timer
from textual.widgets import Label

from audio_api.player import TidalPlayer
from terminal_ui.login import LoginContainer
from terminal_ui.main_view import MainContainer
from terminal_ui.modals import HelpScreen
from tidal_api.errors import SessionExpiredError, TidalError
from tidal_api.provider import TidalDataProvider
from tidal_api.session import TidalSessionManager

APP_DATA_DIR = Path(os.environ.get("TIDALTUI_DATA_DIR", "app_data"))
APP_DATA_DIR.mkdir(parents=True, exist_ok=True)

_log_level_str = os.environ.get("TIDALTUI_LOG_LEVEL", "INFO").upper()
_log_level = getattr(logging, _log_level_str, logging.INFO)
_log_handler = logging.handlers.RotatingFileHandler(
    APP_DATA_DIR / "tidaltui.log",
    maxBytes=5 * 1024 * 1024,
    backupCount=3,
    encoding="utf-8",
)
_log_handler.setFormatter(
    logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
)
logging.basicConfig(handlers=[_log_handler], level=_log_level)

logger = logging.getLogger(__name__)
SESSION_FILE = APP_DATA_DIR / "tidal_session.json"


class TidalTuiApp(App[None]):
    TITLE = "Tidal TUI"
    ENABLE_COMMAND_PALETTE: ClassVar[bool] = False
    CSS_PATH: ClassVar[list[str]] = [  # type: ignore[assignment]  # pyright: ignore[reportIncompatibleVariableOverride]
        "ui_css/main_ui.tcss",
        "ui_css/login_ui.tcss",
    ]

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+c", "quit", "Quit", show=False),
    ]

    session_manager: TidalSessionManager
    data_provider: TidalDataProvider
    player: TidalPlayer
    _notify_timer: Timer | None
    is_first_run: bool

    def __init__(self) -> None:
        super().__init__()
        self.is_first_run = not os.path.exists(SESSION_FILE)
        self.session_manager = TidalSessionManager(SESSION_FILE)
        self.data_provider = TidalDataProvider(self.session_manager, APP_DATA_DIR)
        self.player = TidalPlayer(
            on_track_end=self.handle_track_end, on_error=self.handle_track_error
        )
        self._notify_timer = None

    @override
    def post_message(self, message: Message) -> bool:
        if isinstance(message, events.MouseEvent):
            return False
        return super().post_message(message)

    @override
    def compose(self) -> ComposeResult:
        yield Container(id="root-container")

    def on_mount(self) -> None:
        # Show a loading label immediately so the screen is never blank
        self.query_one("#root-container").mount(
            Label("Connecting to Tidal...", id="loading-label")
        )
        self.startup_check()

    def show_status(self, text: str, is_error: bool = False) -> None:
        color = "#bf616a" if is_error else "#a3be8c"
        try:
            status_label = self.query_one("#status-text", Label)
            shortcuts = self.query_one("#shortcuts-text", Label)

            status_label.update(f"[{color}]{text}[/]")
            status_label.display = True
            shortcuts.display = False
        except NoMatches:
            pass  # widget not yet mounted

        if self._notify_timer is not None:
            self._notify_timer.stop()

        def clear_status() -> None:
            try:
                self.query_one("#status-text", Label).display = False
                self.query_one("#shortcuts-text", Label).display = True
            except NoMatches:
                pass  # widget not yet mounted

        self._notify_timer = self.set_timer(3.0, clear_status)

    def toast(self, text: str, severity: SeverityLevel = "information") -> None:
        """Show a non-blocking notification; safe to call with arbitrary text."""
        self.notify(text, severity=severity, markup=False)

    def report_error(self, err: TidalError) -> None:
        """Toast a domain error; an expired session also sends the user back to login."""
        if isinstance(err, SessionExpiredError):
            self.handle_session_expired()
        else:
            self.toast(str(err), "error")

    def handle_track_end(self, gen: int) -> None:
        self.call_from_thread(self._trigger_next, gen)

    def handle_track_error(self, gen: int) -> None:
        self.call_from_thread(self._trigger_playback_error, gen)

    def _trigger_next(self, gen: int) -> None:
        try:
            main_container = self.query_one(MainContainer)
            main_container.on_track_ended(gen)
        except Exception as e:
            logger.error(f"Failed to auto-advance to next track: {e}")

    def _trigger_playback_error(self, gen: int) -> None:
        try:
            self.query_one(MainContainer).on_playback_error(gen)
        except NoMatches:
            pass  # error arrived after leaving the main view

    @work(thread=True)
    def startup_check(self) -> None:
        file_ok = self.session_manager.load_session_file_only()

        if not file_ok:
            # No session file — go straight to login
            self.call_from_thread(self.show_login)
            return

        # Session file exists: show the UI immediately with cached data.
        # The user sees their library at once; validation happens in parallel.
        self.call_from_thread(self.show_main)

        # Validate token with the API (this is the slow network call)
        valid = self.session_manager.check_session_valid()
        if not valid:
            self.call_from_thread(self.handle_session_expired)

    def _clear_root(self) -> None:
        root = self.query_one("#root-container")
        for child in root.children:
            child.remove()

    def show_login(self) -> None:
        self._clear_root()
        self.query_one("#root-container").mount(
            LoginContainer(
                self.session_manager, on_login_result=self.handle_login_result
            )
        )

    def show_main(self) -> None:
        self._clear_root()
        self.query_one("#root-container").mount(
            MainContainer(
                self.data_provider,
                settings_file=APP_DATA_DIR / "user_settings.json",
                resume_file=APP_DATA_DIR / "resume_state.json",
                cover_dir=APP_DATA_DIR / "covers",
            )
        )
        if self.is_first_run:
            self.push_screen(HelpScreen())
            self.is_first_run = False

    def handle_session_expired(self) -> None:
        if self.query(LoginContainer):
            return  # several workers can fail at once; log in only once
        self.toast(str(SessionExpiredError()), "error")
        self.show_login()

    def handle_login_result(self, success: bool) -> None:
        if success:
            self.show_status("Logged in.")
            self.show_main()
        else:
            self.show_status("Login failed.", is_error=True)
            self.exit(return_code=1)

    async def action_quit(self) -> None:
        try:
            self.query_one(MainContainer).save_resume_state()
        except NoMatches:
            pass  # quit from the login screen
        self.player.stop()

        try:
            temp_file = APP_DATA_DIR / "temp_track.m4a"
            temp_file.unlink(missing_ok=True)
        except Exception as e:
            logger.error(f"Failed to delete temp audio file: {e}")

        self.exit()


def main() -> None:
    app = TidalTuiApp()
    try:
        app.run()
    except KeyboardInterrupt:
        logger.info("Application terminated by user.")
    except Exception as e:
        logger.critical(f"Application crashed: {e}", exc_info=True)


if __name__ == "__main__":
    main()
