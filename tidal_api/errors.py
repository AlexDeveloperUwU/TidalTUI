from requests import ConnectionError as RequestsConnectionError
from requests import HTTPError, Timeout
from tidalapi.exceptions import (
    AbuseDetected,
    AssetNotAvailable,
    AuthenticationError,
    ManifestDecodeError,
    MetadataNotAvailable,
    ObjectNotFound,
    StreamNotAvailable,
    TidalBackoffError,
    TooManyRequests,
    UnknownManifestFormat,
    URLNotAvailable,
)


class TidalError(Exception):
    """A failure the UI can describe to the user; str(err) is the toast text."""

    default_message = "Something went wrong talking to Tidal."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.default_message)


class NetworkError(TidalError):
    default_message = "Network unavailable. Check your connection."


class SessionExpiredError(TidalError):
    default_message = "Session expired. Please log in again."


class TrackUnavailableError(TidalError):
    default_message = "Track is unavailable."


_UNAVAILABLE = (
    ObjectNotFound,
    StreamNotAvailable,
    URLNotAvailable,
    AssetNotAvailable,
    MetadataNotAvailable,
    ManifestDecodeError,
    UnknownManifestFormat,
)
_THROTTLED = (TooManyRequests, TidalBackoffError, AbuseDetected)


def classify(exc: BaseException) -> TidalError:
    """Map any exception raised by tidalapi/requests onto the domain errors."""
    if isinstance(exc, TidalError):
        return exc
    if isinstance(exc, (RequestsConnectionError, Timeout)):
        return NetworkError()
    if isinstance(exc, AuthenticationError):
        return SessionExpiredError()
    if (
        isinstance(exc, HTTPError)
        and exc.response is not None
        and exc.response.status_code == 401
    ):
        return SessionExpiredError()
    if isinstance(exc, _UNAVAILABLE):
        return TrackUnavailableError()
    if isinstance(exc, _THROTTLED):
        return NetworkError("Tidal is rate-limiting requests. Try again shortly.")
    return TidalError()
