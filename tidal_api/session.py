import logging
from concurrent.futures import Future
from pathlib import Path
from typing import Tuple

from tidalapi.exceptions import AuthenticationError
from tidalapi.media import Quality
from tidalapi.session import Session

logger = logging.getLogger(__name__)


class TidalSessionManager:
    def __init__(self, session_file: Path):
        self.session_file = session_file
        self.session = Session()
        self.session.audio_quality = Quality.high_lossless

    def load_session_file_only(self) -> bool:
        """Load session tokens from disk — no API call. Fast."""
        try:
            if not self.session_file.exists():
                return False
            self.session.load_session_from_file(self.session_file)
            logger.info("Session file loaded (not yet verified with API).")
            return True
        except Exception as e:
            logger.error(f"Failed to load session file: {e}")
            return False

    def check_session_valid(self) -> bool:
        """Verify the loaded session is still accepted by the API."""
        try:
            valid = self.session.check_login()
            if valid:
                logger.info("Session verified with API successfully.")
            else:
                logger.warning("Session file loaded but API rejected it.")
            return valid
        except Exception as e:
            logger.error(f"Session API check failed: {e}")
            return False

    def load_existing_session(self) -> bool:
        """Convenience: load file + verify with API in one call."""
        return self.load_session_file_only() and self.check_session_valid()

    def start_oauth_login(self) -> Tuple[str, Future]:
        try:
            logger.info("Starting OAuth device login flow.")
            login, future = self.session.login_oauth()
            return login.verification_uri_complete, future
        except Exception as e:
            logger.error(f"Failed to start OAuth login: {e}")
            raise

    def finalize_oauth_login(self, future: Future) -> bool:
        try:
            future.result()
            if self.session.check_login():
                logger.info("OAuth login successful. Saving session.")
                self.session.save_session_to_file(self.session_file)
                return True
            logger.warning("OAuth future resolved but session validation failed.")
            return False
        except AuthenticationError as e:
            logger.error(f"Authentication error during OAuth login: {e}")
            return False
        except Exception as e:
            logger.error(f"Error finalizing OAuth login: {e}")
            return False

    def get_session(self) -> Session:
        return self.session
