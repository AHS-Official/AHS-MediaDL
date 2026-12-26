"""Tests for the privacy-conscious diagnostics report."""

from unittest.mock import patch

from services.diagnostics_service import build_diagnostics_text


class SettingsStub:
    def get(self, key, default=None):
        return {
            "yt_dlp_preference": "auto",
            "ffmpeg_preference": "system",
            "yt_dlp_remote_ejs": False,
            "cookies_type": "custom",
            "custom_cookies_path": "/home/private/cookies.txt",
        }.get(key, default)


def test_diagnostics_contains_runtime_and_tool_sections():
    with (
        patch("services.diagnostics_service.BinaryManager.get_binary_path", return_value=None),
        patch(
            "services.diagnostics_service.BinaryManager.get_binary_source",
            return_value="missing",
        ),
        patch(
            "services.diagnostics_service.BinaryManager.get_javascript_runtime_status",
            return_value={
                "deno": {"path": "/usr/bin/deno", "version": "deno 2.3.0"},
                "node": {"path": None, "version": None},
                "quickjs": {"path": None, "version": None},
                "bun": {"path": None, "version": None},
            },
        ),
        patch(
            "services.diagnostics_service.BinaryManager.get_ytdlp_ejs_status",
            return_value={"installed": False},
        ),
    ):
        report = build_diagnostics_text(
            SettingsStub(),
            ui_runtime_info={"PySide6": "6.9.0", "Qt": "6.9.0"},
        )

    assert "AHS-MediaDL diagnostics" in report
    assert "PySide6: 6.9.0" in report
    assert "Qt: 6.9.0" in report
    assert "Media tools" in report
    assert "JavaScript runtimes" in report
    assert "deno 2.3.0" in report
    assert "yt_dlp_preference: auto" in report
    assert "ffmpeg_preference: system" in report
    assert "yt-dlp-ejs (host Python)" in report


def test_diagnostics_excludes_cookie_paths_and_secrets():
    with (
        patch("services.diagnostics_service.BinaryManager.get_binary_path", return_value=None),
        patch(
            "services.diagnostics_service.BinaryManager.get_binary_source",
            return_value="missing",
        ),
        patch(
            "services.diagnostics_service.BinaryManager.get_javascript_runtime_status",
            return_value={
                "deno": {"path": None, "version": None},
                "node": {"path": None, "version": None},
                "quickjs": {"path": None, "version": None},
                "bun": {"path": None, "version": None},
            },
        ),
        patch(
            "services.diagnostics_service.BinaryManager.get_ytdlp_ejs_status",
            return_value={"installed": False},
        ),
    ):
        report = build_diagnostics_text(SettingsStub())

    assert "/home/private/cookies.txt" not in report
    assert "custom_cookies_path" not in report
    assert "cookies_type" not in report
    assert "credentials" in report


def test_diagnostics_redacts_home_directory_from_paths():
    home = "/home/alice"
    with (
        patch("services.diagnostics_service.os.path.expanduser", return_value=home),
        patch(
            "services.diagnostics_service.BinaryManager.get_binary_path",
            return_value="/home/alice/.local/share/AHS-MediaDL/bin/yt-dlp",
        ),
        patch(
            "services.diagnostics_service.BinaryManager.get_binary_source",
            return_value="bundled",
        ),
        patch(
            "services.diagnostics_service._binary_version",
            return_value="2026.01.01",
        ),
        patch(
            "services.diagnostics_service.BinaryManager.get_javascript_runtime_status",
            return_value={
                "deno": {"path": "/home/alice/.deno/bin/deno", "version": "deno 2.3.0"},
                "node": {"path": None, "version": None},
                "quickjs": {"path": None, "version": None},
                "bun": {"path": None, "version": None},
            },
        ),
        patch(
            "services.diagnostics_service.BinaryManager.get_ytdlp_ejs_status",
            return_value={"installed": False},
        ),
    ):
        report = build_diagnostics_text(SettingsStub())

    assert "/home/alice" not in report
    assert "~/.local/share/AHS-MediaDL/bin/yt-dlp" in report
    assert "~/.deno/bin/deno" in report
