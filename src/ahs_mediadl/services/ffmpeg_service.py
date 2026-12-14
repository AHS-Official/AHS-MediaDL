"""FFmpeg discovery and yt-dlp postprocessor configuration."""

from __future__ import annotations

from dataclasses import dataclass

from .errors import MissingToolError
from .tools_manager import ToolInfo, ToolsManager


@dataclass(frozen=True, slots=True)
class FFmpegStatus:
    available: bool
    path: str | None
    ffprobe_path: str | None
    version: str | None
    source: str


class FFmpegService:
    def __init__(self, tools_manager: ToolsManager | None = None,
                 *, preference: str = "auto", custom_path: str | None = None) -> None:
        self.tools_manager = tools_manager or ToolsManager()
        self.preference = preference
        self.custom_path = custom_path

    def detect(self) -> FFmpegStatus:
        tool: ToolInfo = self.tools_manager.find_tool(
            "ffmpeg", preference=self.preference, custom_path=self.custom_path
        )
        probe_ok = bool(tool.companion_path)
        return FFmpegStatus(
            available=tool.available and probe_ok,
            path=tool.path,
            ffprobe_path=tool.companion_path,
            version=tool.version,
            source=tool.source,
        )

    def require_available(self) -> FFmpegStatus:
        status = self.detect()
        if not status.available:
            raise MissingToolError("FFmpeg/FFprobe", "FFmpeg and its companion ffprobe executable are required by AHS-MediaDL.")
        return status

    def build_yt_dlp_options(self) -> dict[str, str]:
        status = self.require_available()
        return {"ffmpeg_location": status.path or "ffmpeg"}

    @staticmethod
    def metadata_postprocessor() -> dict[str, str]:
        return {"key": "FFmpegMetadata"}

    @staticmethod
    def thumbnail_postprocessor() -> dict[str, object]:
        # The thumbnail is downloaded only so it can be embedded.  False tells
        # yt-dlp to remove that temporary sidecar after a successful embed.
        return {"key": "EmbedThumbnail", "already_have_thumbnail": False}

    @staticmethod
    def audio_postprocessor(codec: str = "mp3", quality: str | None = None) -> dict[str, object]:
        result: dict[str, object] = {"key": "FFmpegExtractAudio", "preferredcodec": codec}
        if quality:
            result["preferredquality"] = quality
        return result

    @staticmethod
    def remux_postprocessor(container: str) -> dict[str, str]:
        return {"key": "FFmpegVideoRemuxer", "preferedformat": container}
