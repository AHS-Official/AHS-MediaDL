"""Download and external-tool services for AHS-MediaDL."""

from .errors import (
    DownloadControlRequested,
    ErrorDetails,
    FormatSelectionError,
    InvalidURLServiceError,
    MissingToolError,
    OutputDirectoryError,
    ServiceError,
    UnavailableMediaError,
    classify_download_error,
)
from .ffmpeg_service import FFmpegService, FFmpegStatus
from .file_service import FileService
from .format_selector import (
    RESOLUTION_BANDS,
    FormatChoice,
    MediaFormat,
    build_format_selector,
    build_playlist_format_selector,
    format_option_label,
    build_quick_audio_selector,
    get_available_audio_formats,
    get_available_video_formats,
    build_quick_video_selector,
    build_video_selector,
    select_nearest_video_format,
    select_quick_video_format,
)
from .runtime import DownloadRuntime, create_download_runtime
from .subtitle_service import SubtitleService, SubtitleTrack
from .tools_manager import ToolInfo, ToolSelectionError, ToolsManager
from .tool_installer import ToolArtifact, ToolInstallError, ToolInstaller
from .multi_url_service import MultiURLResult, MultiURLScanService, parse_multi_urls
from .ytdlp_service import DownloadResult, ScanResult, YtDlpService
from .download_worker import YtDlpDownloadWorker

__all__ = [
    "DownloadControlRequested", "ErrorDetails", "FormatSelectionError",
    "InvalidURLServiceError", "MissingToolError", "OutputDirectoryError",
    "ServiceError", "UnavailableMediaError", "classify_download_error",
    "FFmpegService", "FFmpegStatus", "FileService", "RESOLUTION_BANDS",
    "FormatChoice", "MediaFormat", "build_format_selector", "build_playlist_format_selector",
    "format_option_label",
    "get_available_audio_formats", "get_available_video_formats",
    "build_quick_audio_selector", "build_quick_video_selector", "build_video_selector", "select_nearest_video_format",
    "select_quick_video_format", "DownloadRuntime", "create_download_runtime",
    "SubtitleService", "SubtitleTrack", "ToolInfo", "ToolSelectionError", "ToolsManager",
    "ToolArtifact", "ToolInstallError", "ToolInstaller",
    "MultiURLResult", "MultiURLScanService", "parse_multi_urls",
    "DownloadResult", "ScanResult", "YtDlpService", "YtDlpDownloadWorker",
]
