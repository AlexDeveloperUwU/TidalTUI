import logging
from pathlib import Path

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container
from textual.widgets import Footer, Header

from terminal_ui.login import LoginContainer
from terminal_ui.mainui import MainContainer
from tidal_api.music import TidalDataProvider
from tidal_api.session import TidalSessionManager

APP_DATA_DIR = Path("app_data")
APP_DATA_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    filename=APP_DATA_DIR / "tidaltui.log",
    filemode="a",
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)
SESSION_FILE = APP_DATA_DIR / "tidal_session.json"


class TidalTuiApp(App):
    ENABLE_COMMAND_PALETTE = False
    THEME = "textual-dark"

    BINDINGS = [
        Binding("q", "quit", "Quit", show=True),
    ]

    CSS = """
    /* ── Variables ──────────────────────────────────────────────────── */

    $bg:        #0d0d0d;
    $bg-panel:  #111111;
    $border:    #2a2a2a;
    $text:      #d4d4d4;
    $text-dim:  #888888;
    $accent:    #5e81f4;
    $highlight: #1a1f2e;

    /* ── Screen ─────────────────────────────────────────────────────── */

    Screen {
        background: $bg;
        color: $text;
    }

    /* ── Header ─────────────────────────────────────────────────────── */

    Header {
        background: $bg;
        color: $text-dim;
        height: 1;
        dock: top;
        border: none;
    }

    /* Nuke the spinner icon — zero-width, hidden */
    Header > .header--icon {
        display: none;
        width: 0;
        min-width: 0;
        padding: 0;
        margin: 0;
    }

    Header > .header--title {
        color: $text-dim;
        text-style: none;
        background: $bg;
        content-align: center middle;
    }

    /* Clock — match header background exactly */
    Header > .header--clock {
        color: $text-dim;
        text-style: none;
        background: $bg;
        border: none;
        padding: 0 1;
    }

    /* ── Footer ─────────────────────────────────────────────────────── */

    Footer {
        background: $bg;
        color: $text-dim;
        height: 1;
        border-top: solid $border;
    }

    Footer > .footer--key {
        background: $bg;
        color: $accent;
        text-style: none;
        padding: 0 1;
    }

    Footer > .footer--description {
        color: $text-dim;
        background: $bg;
    }

    Footer > .footer--highlight {
        background: $bg;
    }

    Footer > .footer--highlight-key {
        background: $bg;
        color: $accent;
        padding: 0 1;
    }

    /* ── Root ───────────────────────────────────────────────────────── */

    #root-container {
        width: 100%;
        height: 100%;
    }

    /* ── Login ──────────────────────────────────────────────────────── */

    #login-dialog {
        width: 60;
        height: auto;
        padding: 2 4;
        border: solid $border;
        background: $bg-panel;
        content-align: center middle;
    }

    .title {
        color: $text;
        text-style: bold;
        margin-bottom: 1;
        content-align: center middle;
        width: 100%;
    }

    #status-label {
        text-align: center;
        color: $text-dim;
        width: 100%;
    }

    #url-label {
        color: $accent;
        text-style: bold;
        text-align: center;
        width: 100%;
    }

    /* ── Sidebar ────────────────────────────────────────────────────── */

    .section-title {
        padding: 1 2;
        width: 100%;
        color: $text-dim;
        text-style: none;
    }

    #sidebar {
        width: 18;
        height: 100%;
        border-right: solid $border;
        background: $bg;
    }

    #library-menu {
        border: none;
        padding: 0 1;
        background: transparent;
        color: $text;
    }

    OptionList > .option-list--option {
        color: $text;
        padding: 0 1;
    }

    OptionList > .option-list--option-highlighted {
        background: $highlight;
        color: $accent;
    }

    OptionList:focus > .option-list--option-highlighted {
        background: $highlight;
        color: $accent;
    }

    /* ── Content ────────────────────────────────────────────────────── */

    #content-area {
        width: 1fr;
        height: 100%;
        background: $bg;
    }

    #main-table {
        height: 1fr;
        border: none;
        padding: 0 1;
        background: transparent;
    }

    DataTable {
        background: transparent;
        color: $text;
    }

    DataTable > .datatable--header {
        background: $bg;
        color: $text-dim;
        text-style: none;
        border-bottom: solid $border;
    }

    DataTable > .datatable--cursor {
        background: $highlight;
        color: $accent;
    }

    DataTable > .datatable--hover {
        background: $highlight;
    }

    DataTable > .datatable--even-row {
        background: transparent;
    }

    DataTable > .datatable--odd-row {
        background: transparent;
    }
    """

    def __init__(self):
        super().__init__()
        self.session_manager = TidalSessionManager(SESSION_FILE)
        self.data_provider = TidalDataProvider(self.session_manager)

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Container(id="root-container")
        yield Footer()

    def on_mount(self) -> None:
        self.startup_check()

    @work(thread=True)
    def startup_check(self) -> None:
        file_ok = self.session_manager.load_session_file_only()

        if file_ok:
            self.call_from_thread(self.show_main)
            valid = self.session_manager.check_session_valid()
            if not valid:
                self.call_from_thread(self.handle_session_expired)
        else:
            self.call_from_thread(self.show_login)

    def show_login(self) -> None:
        root = self.query_one("#root-container")
        root.mount(
            LoginContainer(
                self.session_manager, on_login_result=self.handle_login_result
            )
        )

    def show_main(self) -> None:
        root = self.query_one("#root-container")
        root.mount(MainContainer(self.data_provider))

    def handle_session_expired(self) -> None:
        try:
            self.query_one(MainContainer).remove()
        except Exception:
            pass
        self.notify("Session expired — please log in again.", severity="warning")
        self.show_login()

    def handle_login_result(self, success: bool) -> None:
        if success:
            self.query_one(LoginContainer).remove()
            self.show_main()
        else:
            self.notify(
                "Login failed. Please check the logs and restart.", severity="error"
            )
            self.exit(1)


def main():
    app = TidalTuiApp()
    app.run()


if __name__ == "__main__":
    main()
