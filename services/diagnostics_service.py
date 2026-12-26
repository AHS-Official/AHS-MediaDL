"""Build a privacy-conscious application diagnostics report."""

from __future__ import annotations

import importlib.metadata
import os
import platform
import re
import subprocess
from pathlib import Path
from typing import Any

from services.binary_manager import BinaryManager


def _application_version() -> str:
    try:
        return importlib.metadata.version("ahs-mediadl")
    except importlib.metadata.PackageNotFoundError:
        project_file = Path(__file__).resolve().parents[1] / "pyproject.toml"
        try:
            project_text = project_file.read_text(encoding="utf-8")
        except OSError:
            return "source checkout"
        match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', project_text)
        return match.group(1) if match else "source checkout"


def _redact_path(path: str | None) -> str:
    """Replace the current user's home directory prefix with '~' in diagnostics."""
    if not path:
        return "not found"
    home = os.path.expanduser("~").rstrip("/\\")
    if home and path == home:
        return "~"
    if home and (path.startswith(home + "/") or path.startswith(home + "\\")):
        return "~" + path[len(home) :]
    return path


def _binary_version(path: str | None, tool_name: str) -> str:
    if not path:
        return "not found"
    args = [path, "--version"] if tool_name == "yt-dlp" else [path, "-version"]
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unavailable"
    output = (result.stdout or result.stderr or "").strip()
    return output.splitlines()[0][:160] if output else "unknown"


def build_diagnostics_text(
    settings_manager: Any | None = None,
    *,
    ui_runtime_info: dict[str, str] | None = None,
) -> str:
    """Return useful diagnostics without exposing cookies, tokens, or private settings."""
    lines = [
        "AHS-MediaDL diagnostics",
        "=======================",
        f"Application: {_application_version()}",
        f"Python: {platform.python_version()}",
        f"Python implementation: {platform.python_implementation()}",
        f"Platform: {platform.platform()}",
        f"Architecture: {platform.machine() or 'unknown'}",
    ]

    runtime_info = ui_runtime_info or {}
    lines.extend(
        [
            f"PySide6: {runtime_info.get('PySide6', 'unavailable')}",
            f"Qt: {runtime_info.get('Qt', 'unavailable')}",
        ]
    )

    lines.extend(["", "Media tools", "-----------"])
    for tool_name in ("yt-dlp", "ffmpeg", "ffprobe"):
        path = BinaryManager.get_binary_path(tool_name)
        source = BinaryManager.get_binary_source(tool_name)
        version = _binary_version(path, tool_name)
        lines.append(f"{tool_name}: {version}")
        lines.append(f"  source: {source}")
        lines.append(f"  path: {_redact_path(path)}")

    lines.extend(["", "JavaScript runtimes", "-------------------"])
    runtimes = BinaryManager.get_javascript_runtime_status()
    for runtime_name in ("deno", "node", "quickjs", "bun"):
        info = runtimes.get(runtime_name, {})
        if info.get("path"):
            lines.append(
                f"{runtime_name}: {info.get('version') or 'unknown'} "
                f"({_redact_path(info.get('path'))})"
            )
        else:
            lines.append(f"{runtime_name}: not found")

    ejs = BinaryManager.get_ytdlp_ejs_status()
    if ejs.get("installed"):
        lines.append(f"yt-dlp-ejs (host Python): {ejs.get('version')}")
    else:
        lines.append(
            "yt-dlp-ejs (host Python): not detected; standalone yt-dlp builds may bundle EJS"
        )

    if settings_manager is not None:
        lines.extend(["", "Tool preferences", "----------------"])
        for key in ("yt_dlp_preference", "ffmpeg_preference", "yt_dlp_remote_ejs"):
            value = settings_manager.get(key, None)
            if value is not None:
                lines.append(f"{key}: {value}")

    lines.extend(
        [
            "",
            "Privacy note: cookie contents, cookie-file paths, credentials, and tokens "
            "are intentionally excluded.",
        ]
    )
    return "\n".join(lines)
