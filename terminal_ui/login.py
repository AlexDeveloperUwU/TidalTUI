import logging
from typing import Callable

from textual import work
from textual.app import ComposeResult
from textual.containers import Center, Container, Middle, Vertical
from textual.widgets import Label, LoadingIndicator

from tidal_api.session import TidalSessionManager

logger = logging.getLogger(__name__)


class LoginContainer(Container):
    def __init__(
        self,
        session_manager: TidalSessionManager,
        on_login_result: Callable[[bool], None],
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.session_manager = session_manager
        self.on_login_result = on_login_result

    def compose(self) -> ComposeResult:
        with Center():
            with Middle():
                with Vertical(id="login-dialog"):
                    yield Label("Tidal Authentication Required", classes="title")
                    yield Label("Initializing connection...", id="status-label")
                    yield Label("", id="url-label")
                    yield LoadingIndicator()

    def on_mount(self) -> None:
        self.trigger_login()

    @work(thread=True)
    def trigger_login(self) -> None:
        try:
            login_url, future = self.session_manager.start_oauth_login()
            self.app.call_from_thread(self.update_ui_with_url, login_url)

            success = self.session_manager.finalize_oauth_login(future)
            self.app.call_from_thread(self.on_login_result, success)
        except Exception as e:
            logger.error(f"Login process failed: {e}")
            self.app.call_from_thread(self.on_login_result, False)

    def update_ui_with_url(self, url: str) -> None:
        status_text = (
            "A browser tab should have opened.\n"
            "If it opened the wrong browser, please CTRL+Click or copy the link below:"
        )
        self.query_one("#status-label", Label).update(status_text)
        self.query_one("#url-label", Label).update(f"\n{url}\n")
