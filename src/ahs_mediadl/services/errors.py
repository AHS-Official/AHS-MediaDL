"""Structured, user-safe errors for downloader services."""

from __future__ import annotations

from dataclasses import dataclass


class ServiceError(RuntimeError):
    """Base class for expected service-layer failures."""

    code = "service_error"


class MissingToolError(ServiceError):
    code = "missing_tool"

    def __init__(self, tool_name: str, message: str | None = None) -> None:
        self.tool_name = tool_name
        super().__init__(message or f"Required tool is not available: {tool_name}")


class InvalidURLServiceError(ServiceError):
    code = "invalid_url"


class UnavailableMediaError(ServiceError):
    code = "media_unavailable"


class OutputDirectoryError(ServiceError):
    code = "output_directory"


class FormatSelectionError(ServiceError):
    code = "format_selection"


class DownloadControlRequested(Exception):
    """Internal signal used by a worker to stop at a yt-dlp hook boundary."""


@dataclass(frozen=True, slots=True)
class ErrorDetails:
    code: str
    user_message: str
    technical_message: str
    retryable: bool = False


def classify_download_error(error: BaseException) -> ErrorDetails:
    """Map common failures to concise English UI messages and retryability."""
    raw = str(error).strip() or error.__class__.__name__
    lowered = raw.lower()

    if isinstance(error, MissingToolError):
        return ErrorDetails(error.code, "A required media tool is missing.", raw, False)
    if isinstance(error, OutputDirectoryError):
        return ErrorDetails(error.code, "The selected download folder is not available or writable.", raw, False)
    if isinstance(error, InvalidURLServiceError):
        return ErrorDetails(error.code, "The URL is invalid or not supported.", raw, False)
    if isinstance(error, UnavailableMediaError):
        return ErrorDetails(error.code, "This media is private, deleted, or unavailable.", raw, False)

    invalid_url_terms = (
        "unsupported url", "no suitable extractor", "not a valid url",
        "invalid url", "no video formats found",
    )
    if any(term in lowered for term in invalid_url_terms):
        return ErrorDetails("invalid_url", "The URL is invalid or not supported.", raw, False)

    unavailable_terms = (
        "private video", "video unavailable", "has been removed", "account associated",
        "not available in your country", "members-only", "members only", "geo-restricted",
    )
    if any(term in lowered for term in unavailable_terms):
        return ErrorDetails("media_unavailable", "This media is private, deleted, or unavailable.", raw, False)

    storage_terms = ("no space left on device", "permission denied", "read-only file system", "disk quota exceeded")
    if any(term in lowered for term in storage_terms):
        return ErrorDetails("storage_error", "The download folder cannot store this file.", raw, False)

    network_terms = (
        "timed out", "timeout", "connection reset", "connection aborted", "temporary failure",
        "name or service not known", "network is unreachable", "remote end closed",
        "connection refused", "incomplete read", "http error 408", "http error 425",
        "http error 429", "http error 500", "http error 502", "http error 503",
        "http error 504", "503 service unavailable", "502 bad gateway",
    )
    retryable = any(term in lowered for term in network_terms)
    code = "network_error" if retryable else "download_error"
    message = "A temporary network or server error occurred." if retryable else "The download could not be completed."
    return ErrorDetails(code, message, raw, retryable)
