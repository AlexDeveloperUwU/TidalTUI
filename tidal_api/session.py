import logging
import os
from concurrent.futures import Future
from pathlib import Path

from tidalapi.exceptions import AuthenticationError
from tidalapi.media import Quality
from tidalapi.session import Session

from tidal_api.quality import quality_from_name

logger = logging.getLogger(__name__)


class TidalSessionManager:
    session_file: Path
    session: Session

    def __init__(self, session_file: Path) -> None:
        self.session_file = session_file
        self.session = Session()
        self.set_quality(quality_from_name(os.environ.get("TIDALTUI_QUALITY")))

    @property
    def quality(self) -> Quality:
        return Quality(self.session.audio_quality)

    def set_quality(self, quality: Quality) -> None:
        self.session.audio_quality = quality

    def load_session_file_only(self) -> bool:
        try:
            if not self.session_file.exists():
                return False
            _ = self.session.load_session_from_file(self.session_file)
            logger.info("Session file loaded (not yet verified with API).")
            return True
        except Exception as e:
            logger.error(f"Failed to load session file: {e}")
            return False

    def check_session_valid(self) -> bool:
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
        return self.load_session_file_only() and self.check_session_valid()

    def start_oauth_login(self) -> tuple[str, Future[bool]]:
        try:
            logger.info("Starting OAuth device login flow.")
            login, future = self.session.login_oauth()
            return login.verification_uri_complete, future
        except Exception as e:
            logger.error(f"Failed to start OAuth login: {e}")
            raise

    def finalize_oauth_login(self, future: Future[bool]) -> bool:
        try:
            _ = future.result()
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

    def get_username(self) -> str | None:
        """Return display name from the loaded session user, or None if unavailable."""
        user = getattr(self.session, "user", None)
        if user is None:
            return None
        for attr in ("first_name", "username", "email"):
            value = getattr(user, attr, None)
            if value and isinstance(value, str):
                return value
        uid = getattr(user, "id", None)
        return str(uid) if uid else None
