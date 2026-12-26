"""Build yt-dlp command-line arguments for an individual download."""

from __future__ import annotations

import os
from typing import Any

from core.ffmpeg_handler import get_ffmpeg_path
from services.yt_dlp_service import get_custom_ytdlp_args, get_ytdlp_cli_args
from utils.locales import tr
from utils.settings_protocol import SettingsProvider

DEFAULT_FILENAME_TEMPLATE = "%(title)s.%(ext)s"


def is_valid_filename_template(template: str) -> bool:
    """Return True when a custom yt-dlp filename template stays relative."""
    normalized_template = str(template or "").strip().replace("\\", "/")
    if not normalized_template or normalized_template == DEFAULT_FILENAME_TEMPLATE:
        return True
    is_windows_absolute = (
        len(normalized_template) >= 3 and normalized_template[1:3] == ":/"
    )
    return not (
        normalized_template.startswith("/")
        or is_windows_absolute
        or any(part == ".." for part in normalized_template.split("/"))
    )


def build_download_cli_args(
    *,
    settings: SettingsProvider,
    url: str,
    format_code: str,
    save_path: str,
    base_path: str,
    sub_lang: str | None,
    subtitle_kind: str | None,
    download_options: dict[str, Any] | None,
    current_limit: str | int | float | None = None,
    format_override: str | None = None,
    skip_subs: bool = False,
) -> list[str]:
    """Build a yt-dlp argument list from the current download's explicit options."""
    args = get_ytdlp_cli_args(settings)
    filename_template = str(
        settings.get("filename_template", DEFAULT_FILENAME_TEMPLATE) or ""
    ).strip()
    output_directory = os.path.dirname(os.path.abspath(base_path))
    if output_directory:
        os.makedirs(output_directory, exist_ok=True)
    output_template = f"{base_path.replace('%', '%%')}.%(ext)s"
    use_custom_template = bool(
        filename_template and filename_template != DEFAULT_FILENAME_TEMPLATE
    )
    if use_custom_template:
        normalized_template = filename_template.replace("\\", "/")
        if not is_valid_filename_template(filename_template):
            raise ValueError(tr("filename_template_invalid"))
        filename_prefix = str((download_options or {}).get("filename_prefix") or "")
        if filename_prefix:
            template_directory, template_name = os.path.split(normalized_template)
            filename_template = os.path.join(
                template_directory, filename_prefix + template_name
            )
        output_template = os.path.join(os.path.dirname(base_path), filename_template)

    try:
        concurrent_fragments = int(settings.get("concurrent_fragments", 4))
    except (TypeError, ValueError):
        concurrent_fragments = 4
    concurrent_fragments = max(1, min(16, concurrent_fragments))

    args += [
        "-o",
        output_template,
        "-N",
        str(concurrent_fragments),
        "--no-colors",
        "--no-warnings",
        "--newline",
        "-c",
        "-R",
        "5",
        "--fragment-retries",
        "5",
        "--retry-sleep",
        "http:1",
        "--socket-timeout",
        "20",
    ]

    if current_limit:
        args += ["-r", str(current_limit)]

    ffmpeg_path = get_ffmpeg_path()
    if not ffmpeg_path:
        raise Exception(tr("error_ffmpeg_missing"))
    args += ["--ffmpeg-location", os.path.dirname(ffmpeg_path)]

    selected_tracks = (
        download_options.get("subtitle_tracks") if download_options is not None else None
    )
    if selected_tracks is not None and not skip_subs:
        manual_languages = []
        automatic_languages = []
        for track in selected_tracks:
            if not isinstance(track, dict):
                continue
            language = str(track.get("language", "")).strip()
            if not language:
                continue
            kind = str(track.get("kind", "manual")).lower()
            target = automatic_languages if kind in {"auto", "automatic"} else manual_languages
            if language not in target:
                target.append(language)

        all_languages = list(dict.fromkeys(manual_languages + automatic_languages))
        if manual_languages:
            args.append("--write-subs")
        if automatic_languages:
            args.append("--write-auto-subs")
        if all_languages:
            args += [
                "--sub-langs",
                ",".join(all_languages),
                "--sub-format",
                str(download_options.get("subtitle_format", "srt")),
            ]
    elif sub_lang and not skip_subs:
        subtitle_flag = "--write-auto-sub" if subtitle_kind == "auto" else "--write-sub"
        args += [
            subtitle_flag,
            "--sub-langs",
            sub_lang,
            "--sub-format",
            "srt",
        ]

    fmt = format_override or format_code
    if fmt.startswith("audio:"):
        parts = fmt.split(":")
        audio_container = (
            download_options.get("audio_format") if download_options is not None else None
        ) or settings.get("audio_container", "mp3")
        if len(parts) == 4:
            _, format_id, _orig_ext, bitrate = parts
        elif len(parts) == 3:
            _, _codec, bitrate = parts
            format_id = "bestaudio/best"
        else:
            bitrate = "128"
            format_id = "bestaudio/best"
        extract_codec = audio_container
        if audio_container == "mp4":
            extract_codec = "m4a"
        elif audio_container == "mkv":
            extract_codec = "mka"
        args += [
            "-f",
            format_id,
            "-x",
            "--audio-format",
            extract_codec,
            "--audio-quality",
            str(bitrate),
        ]
    else:
        quality_fallback = settings.get("quality_fallback", True)
        if not quality_fallback and "<=" in fmt:
            strict_format = fmt.replace("<=", "=")
            if strict_format.endswith("/best"):
                strict_format = strict_format[:-5]
            args += ["-f", strict_format]
        else:
            args += ["-f", fmt]

        chosen_ext = os.path.splitext(save_path)[1].lower().replace(".", "")
        if chosen_ext in ["mp4", "mkv", "mov", "webm"]:
            merge_ext = "mp4" if chosen_ext == "mov" else chosen_ext
            args += ["--merge-output-format", merge_ext]
            if chosen_ext in ["mp4", "mov"]:
                args += ["--postprocessor-args", "Merger:-c:a aac"]

    if download_options is None:
        args += [
            "--add-metadata",
            "--convert-thumbnails",
            "jpg",
            "--embed-thumbnail",
            "--parse-metadata",
            "%(upload_date>%Y)s:%(meta_date)s",
        ]
    else:
        if download_options.get("embed_metadata", True):
            args += [
                "--add-metadata",
                "--parse-metadata",
                "%(upload_date>%Y)s:%(meta_date)s",
            ]
        if download_options.get("embed_thumbnail", True):
            args += ["--convert-thumbnails", "jpg", "--embed-thumbnail"]

    args += [
        "--progress-template",
        "download-progress:%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s|%(progress._downloaded_bytes_str)s|%(progress._total_bytes_str)s|%(progress.status)s|%(progress.filename)s",
    ]
    if use_custom_template:
        args += ["--print", "after_move:__AHS_FILEPATH__%(filepath)s"]

    args.extend(get_custom_ytdlp_args(settings))
    args.append(url)
    return args
