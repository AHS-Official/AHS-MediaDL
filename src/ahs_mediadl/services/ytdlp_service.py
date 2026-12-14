"""Isolated yt-dlp Python API integration for scans and individual downloads."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Callable

from ..core.models import DownloadTask
from .errors import DownloadControlRequested, FormatSelectionError, classify_download_error
from .ffmpeg_service import FFmpegService
from .file_service import FileService
from .format_selector import (
    build_playlist_format_selector, build_quick_audio_selector,
    build_quick_video_selector, build_video_selector,
    select_nearest_video_format, select_quick_video_format,
)
from .playlist_service import is_dynamic_mix, normalize_playlist_entry
from .subtitle_service import SubtitleService


LOGGER = logging.getLogger(__name__)
YDLFactory = Callable[[dict[str, Any]], Any]


def _default_ydl_factory(options: dict[str, Any]) -> Any:
    try:
        import yt_dlp
    except ImportError as exc:  # pragma: no cover - depends on host installation
        raise RuntimeError("yt-dlp Python package is not installed in this environment") from exc
    return yt_dlp.YoutubeDL(options)


def _default_download_cancelled(message: str) -> BaseException:
    try:
        from yt_dlp.utils import DownloadCancelled
        return DownloadCancelled(message)
    except ImportError:  # pragma: no cover - only used without yt-dlp
        return DownloadControlRequested(message)


@dataclass(frozen=True, slots=True)
class ScanResult:
    info: dict[str, Any]
    subtitle_tracks: tuple
    playlist_entries: tuple[dict[str, Any], ...] = ()
    is_playlist: bool = False
    is_mix: bool = False
    playlist_count: int | None = None
    available_count: int = 0


@dataclass(frozen=True, slots=True)
class DownloadResult:
    info: dict[str, Any]
    filepath: str
    title: str
    subtitle_status: str = ""


class YtDlpService:
    def __init__(self, *, ydl_factory: YDLFactory | None = None,
                 ffmpeg_service: FFmpegService | None = None,
                 file_service: FileService | None = None,
                 subtitle_service: SubtitleService | None = None,
                 download_cancelled_factory: Callable[[str], BaseException] | None = None) -> None:
        self._ydl_factory = ydl_factory or _default_ydl_factory
        self.ffmpeg_service = ffmpeg_service or FFmpegService()
        self.file_service = file_service or FileService()
        self.subtitle_service = subtitle_service or SubtitleService()
        self._download_cancelled_factory = download_cancelled_factory or _default_download_cancelled

    def scan(
        self,
        url: str,
        *,
        allow_playlist: bool = False,
        mix_limit: int = 25,
        on_playlist_entry: Callable[[dict[str, Any]], None] | None = None,
    ) -> ScanResult:
        """Scan one URL or enumerate a playlist without probing every format.

        Playlist extraction is flat and lazy. Entry callbacks therefore arrive
        progressively, and per-video formats/subtitles are inspected only when
        an individual playlist task starts downloading.
        """
        cleaned = str(url or "").strip()
        if not cleaned:
            raise ValueError("A URL is required for metadata extraction.")
        if isinstance(mix_limit, bool) or not isinstance(mix_limit, int) or not 1 <= mix_limit <= 500:
            raise ValueError("Mix item limit must be between 1 and 500.")
        options = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": not allow_playlist,
            "ignoreerrors": bool(allow_playlist),
        }
        if allow_playlist:
            options.update({"extract_flat": "in_playlist", "lazy_playlist": True})
        with self._ydl_factory(options) as ydl:
            info = ydl.extract_info(cleaned, download=False)
            if not isinstance(info, dict):
                raise ValueError("yt-dlp did not return media information.")

            is_playlist = info.get("_type") in {"playlist", "multi_video"} or "entries" in info
            if is_playlist:
                dynamic_mix = is_dynamic_mix(info, cleaned)
                entry_limit = mix_limit if dynamic_mix else None
                parent_extractor = str(info.get("extractor_key") or info.get("extractor") or "")
                raw_entries = info.get("entries") or ()
                entries: list[dict[str, Any]] = []
                for raw_index, raw_entry in enumerate(raw_entries, start=1):
                    normalized = normalize_playlist_entry(
                        raw_entry, raw_index, parent_extractor=parent_extractor
                    )
                    if normalized is None:
                        continue
                    entries.append(normalized)
                    if on_playlist_entry is not None:
                        on_playlist_entry(dict(normalized))
                    if entry_limit is not None and len(entries) >= entry_limit:
                        break
                if not entries:
                    raise ValueError("No available videos were found in this playlist.")
                result_info = dict(info)
                result_info["entries"] = entries
                total = info.get("playlist_count") or info.get("n_entries")
                try:
                    total = int(total) if total is not None else None
                except (TypeError, ValueError):
                    total = None
                return ScanResult(
                    info=result_info,
                    subtitle_tracks=(),
                    playlist_entries=tuple(entries),
                    is_playlist=True,
                    is_mix=dynamic_mix,
                    playlist_count=total,
                    available_count=len(entries),
                )

        tracks = self.subtitle_service.collect_tracks(info)
        return ScanResult(info=info, subtitle_tracks=tracks)

    def build_download_options(
        self,
        task: DownloadTask,
        *,
        progress_hook: Callable[[dict[str, Any]], None],
        postprocessor_hook: Callable[[dict[str, Any]], None],
        ffmpeg_options: dict[str, str] | None = None,
        dynamic_subtitle_options: dict[str, Any] | None = None,
        format_override: str | None = None,
    ) -> dict[str, Any]:
        """Build options while preserving the existing task model and defaults."""
        ffmpeg_options = ffmpeg_options or self.ffmpeg_service.build_yt_dlp_options()
        output_template = self.file_service.build_output_template(task)
        extra = task.extra_data

        embed_metadata = bool(extra.get("embed_metadata", True))
        embed_thumbnail = bool(extra.get("embed_thumbnail", True))
        convert_audio = bool(task.convert_mp3 or extra.get("convert_audio", False))
        audio_codec = str(extra.get("audio_format") or "mp3")
        audio_quality = str(extra.get("audio_quality") or "192")

        postprocessors: list[dict[str, Any]] = []
        if convert_audio:
            postprocessors.append(self.ffmpeg_service.audio_postprocessor(audio_codec, audio_quality))

        media_kind = str(extra.get("output_kind") or "video").lower()
        video_container = str(extra.get("video_container") or "auto").lower()
        if media_kind == "video" and not convert_audio and video_container in {"mp4", "mkv"}:
            # Remux before metadata and thumbnail embedding so post-processors
            # operate on the final container.  This is stream-copying only.
            postprocessors.append(self.ffmpeg_service.remux_postprocessor(video_container))

        if embed_metadata:
            # Apply metadata to the final container/codec, after conversion/remux.
            postprocessors.append(self.ffmpeg_service.metadata_postprocessor())

        if embed_thumbnail:
            # yt-dlp downloads the thumbnail for embedding.  The postprocessor
            # removes that temporary image after a successful embed.
            postprocessors.append(self.ffmpeg_service.thumbnail_postprocessor())

        selected_format = format_override or task.format_str or "bestvideo+bestaudio/best"
        if extra.get("quick_download"):
            quick_video_quality = extra.get("quick_video_quality")
            quick_audio_quality = extra.get("quick_audio_quality")
            if media_kind == "audio" or task.convert_mp3:
                if quick_audio_quality is not None:
                    selected_format = build_quick_audio_selector(str(quick_audio_quality))
            elif quick_video_quality is not None:
                selected_format = build_quick_video_selector(quick_video_quality)
            elif extra.get("max_video_height") is not None:
                # Compatibility with queued tasks created before quick quality
                # choices were added to the dialog.
                selected_format = build_quick_video_selector(int(extra["max_video_height"]))
        elif extra.get("playlist_item") and (
            "playlist_video_quality" in extra or "playlist_audio_quality" in extra
        ):
            selected_format = build_playlist_format_selector(
                extra.get("playlist_video_quality", "best"),
                str(extra.get("playlist_audio_quality", "best")),
            )

        options: dict[str, Any] = {
            "outtmpl": output_template,
            "format": selected_format,
            "noplaylist": bool(extra.get("noplaylist", True)),
            "quiet": True,
            "no_warnings": True,
            "ignoreerrors": False,
            "continuedl": True,
            "nopart": False,
            "overwrites": False,
            "nooverwrites": False,
            "writethumbnail": embed_thumbnail,
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
            "postprocessors": postprocessors,
            # Application-level retry/backoff is authoritative. Avoid hidden,
            # long yt-dlp retry loops inside an occupied queue slot.
            "retries": 0,
            "fragment_retries": 0,
            "extractor_retries": 0,
            "file_access_retries": 0,
        }
        if media_kind == "video" and not convert_audio and video_container in {"mp4", "mkv"}:
            options["merge_output_format"] = video_container
        options.update(ffmpeg_options)
        has_playlist_quality_selection = (
            bool(extra.get("playlist_item"))
            and not bool(extra.get("quick_download"))
            and (
                "playlist_video_quality" in extra
                or "playlist_audio_quality" in extra
            )
        )
        if has_playlist_quality_selection and bool(extra.get("prefer_mp4", True)):
            # Keep MP4 as a tie-break preference without enumerating every
            # playlist entry before the queued item actually starts.
            options["format_sort"] = ["height", "br", "vext"]

        selected_subtitles = list(task.subtitles or [])
        if dynamic_subtitle_options is not None:
            options.update(dynamic_subtitle_options)
        elif selected_subtitles:
            options.update(self.subtitle_service.build_legacy_selection_options(
                selected_subtitles,
                subtitle_format=str(extra.get("subtitle_format") or "srt"),
                embed=bool(extra.get("embed_subtitles", False)) and media_kind == "video",
            ))
        return options

    def download(
        self,
        task: DownloadTask,
        *,
        should_abort: Callable[[], bool],
        on_progress: Callable[[dict[str, Any]], None],
        on_processing: Callable[[dict[str, Any]], None],
        on_paths: Callable[..., None],
    ) -> DownloadResult:
        """Perform one attempt. Retry policy is owned by the worker adapter."""
        if should_abort():
            raise DownloadControlRequested("Download control requested before start")

        def progress_hook(data: dict[str, Any]) -> None:
            filename = data.get("filename")
            temporary = data.get("tmpfilename")
            info_dict = data.get("info_dict") or {}
            on_paths(filename, temporary, allowed_directory=task.download_dir)
            if should_abort():
                raise self._download_cancelled_factory("Download paused or cancelled by the user")
            if data.get("status") == "finished":
                on_processing(data)
            elif data.get("status") == "downloading":
                on_progress(data)

        def postprocessor_hook(data: dict[str, Any]) -> None:
            info_dict = data.get("info_dict") or {}
            on_paths(
                info_dict.get("filepath"),
                info_dict.get("_filename"),
                allowed_directory=task.download_dir,
            )
            if should_abort():
                raise self._download_cancelled_factory("Download paused or cancelled by the user")
            if data.get("status") in {"started", "processing"}:
                on_processing(data)

        # Fail before recording task-owned filesystem state when FFmpeg is
        # unavailable; the approved application behavior is to stop downloads.
        ffmpeg_options = self.ffmpeg_service.build_yt_dlp_options()

        dynamic_subtitle_options = None
        subtitle_status = ""
        subtitle_languages: tuple[str, ...] = ()
        format_override = None
        extra = task.extra_data
        is_playlist_item = bool(extra.get("playlist_item"))
        smart = extra.get("smart_subtitles") if isinstance(extra.get("smart_subtitles"), dict) else {}
        smart_enabled = bool(smart.get("enabled")) and not bool(extra.get("quick_download"))
        requested_height = extra.get("requested_playlist_height")
        prefer_mp4 = bool(extra.get("prefer_mp4", True))
        has_playlist_quality_selection = (
            "playlist_video_quality" in extra or "playlist_audio_quality" in extra
        )
        needs_item_scan = is_playlist_item and not bool(extra.get("quick_download")) and (
            smart_enabled
            or requested_height is not None
            or (prefer_mp4 and not has_playlist_quality_selection)
        )

        if needs_item_scan:
            # Inspect each video only when its queue slot starts. This keeps
            # playlist scanning lightweight and applies caption policy per item.
            item_scan = self.scan(task.url, allow_playlist=False)
            item_info = item_scan.info
            if not bool(task.convert_mp3) and not has_playlist_quality_selection:
                if requested_height is not None:
                    choice = select_nearest_video_format(
                        item_info,
                        int(requested_height),
                        output_container="mp4" if prefer_mp4 else None,
                    )
                    format_override = build_video_selector(choice)
                    extra["resolved_playlist_quality"] = choice.label
                elif prefer_mp4:
                    try:
                        choice = select_quick_video_format(item_info, output_container="mp4")
                        format_override = build_video_selector(choice)
                        extra["resolved_playlist_quality"] = choice.label
                    except FormatSelectionError:
                        # If flat metadata lacks usable format details, let yt-dlp
                        # apply its native best-quality selector without MP4 bias.
                        pass
            if smart_enabled:
                selection = self.subtitle_service.select_smart_tracks(
                    item_info,
                    primary_language=str(smart.get("primary_language") or "ar"),
                    secondary_language=str(smart.get("secondary_language") or "en"),
                    allow_any_language=bool(smart.get("allow_any_language")),
                )
                dynamic_subtitle_options = self.subtitle_service.build_smart_options(
                    selection,
                    subtitle_format=str(smart.get("format") or "srt"),
                    embed=bool(smart.get("embed")),
                )
                subtitle_languages = selection.languages
                subtitle_status = selection.status

        self.file_service.begin_task(task)
        options = self.build_download_options(
            task,
            progress_hook=progress_hook,
            postprocessor_hook=postprocessor_hook,
            ffmpeg_options=ffmpeg_options,
            dynamic_subtitle_options=dynamic_subtitle_options,
            format_override=format_override,
        )
        if should_abort():
            raise DownloadControlRequested("Download control requested before yt-dlp start")

        with self._ydl_factory(options) as ydl:
            info = ydl.extract_info(task.url, download=True)
            if not isinstance(info, dict):
                raise RuntimeError("yt-dlp did not return a completed media result.")
            filepath = self.file_service.resolve_final_filepath(info, ydl)
            on_paths(filepath, allowed_directory=task.download_dir)

        if smart_enabled and len(subtitle_languages) == 1:
            self.file_service.normalize_single_subtitle_filename(
                task, filepath, subtitle_languages[0]
            )

        if should_abort():
            raise DownloadControlRequested("Download control requested after yt-dlp completed")
        title = str(info.get("title") or task.title or "")
        return DownloadResult(
            info=info, filepath=filepath, title=title, subtitle_status=subtitle_status
        )

    @staticmethod
    def error_details(error: BaseException):
        return classify_download_error(error)
