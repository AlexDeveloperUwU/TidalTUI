import logging
import webbrowser
from collections.abc import Callable
from typing import cast, override

from textual import on, work
from textual.app import ComposeResult
from textual.containers import Center, Container, Horizontal, Middle, Vertical
from textual.widgets import Button, Label

from terminal_ui.protocols import AppWithExtended
from terminal_ui.utils import faced
from tidal_api.session import TidalSessionManager

logger = logging.getLogger(__name__)


class LoginContainer(Container):
    session_manager: TidalSessionManager
    on_login_result: Callable[[bool], None]
    _login_url: str

    def __init__(
        self,
        session_manager: TidalSessionManager,
        on_login_result: Callable[[bool], None],
        id: str | None = None,
    ) -> None:
        super().__init__(id=id)
        self.session_manager = session_manager
        self.on_login_result = on_login_result
        self._login_url = ""

    @property
    def _app(self) -> AppWithExtended:
        return cast(AppWithExtended, cast(object, self.app))

    @override
    def compose(self) -> ComposeResult:
        with Center(), Middle(), Vertical(id="login-dialog"):
            yield Label("Initializing connection...", id="login-status-label")
            yield Label("", id="url-label")
            with Horizontal(id="login-actions"):
                yield Button("Open Browser", id="btn-browser")
                yield Button("Copy Link", id="btn-copy")

    def on_mount(self) -> None:
        self.query_one("#login-dialog").border_title = "Authentication Required"
        self.query_one("#login-actions").display = False
        self.trigger_login()

    @work(thread=True)
    def trigger_login(self) -> None:
        try:
            login_url, future = self.session_manager.start_oauth_login()
            self.app.call_from_thread(self.setup_auth_options, login_url)

            success = self.session_manager.finalize_oauth_login(future)
            self.app.call_from_thread(self.on_login_result, success)
        except Exception as e:
            logger.error(f"Login process failed: {e}")
            self.app.call_from_thread(self.on_login_result, False)

    def setup_auth_options(self, url: str) -> None:
        self._login_url = url
        self.query_one("#login-status-label", Label).update(
            faced(self.app, "Please authenticate via the link below:", "(๑•̀ㅂ•́)و")
        )
        self.query_one("#url-label", Label).update(f"\n{url}\n")
        self.query_one("#login-actions").display = True
        self.query_one("#btn-browser").focus()

        self._app.show_status("Action required: Press Enter to open browser.")

    @on(Button.Pressed, "#btn-browser")
    def open_browser(self) -> None:
        if self._login_url:
            webbrowser.open(self._login_url)
            self._app.show_status("Browser opened.")

    @on(Button.Pressed, "#btn-copy")
    def copy_link(self) -> None:
        if self._login_url:
            self.app.copy_to_clipboard(self._login_url)
            self._app.show_status("Link copied to clipboard.")
