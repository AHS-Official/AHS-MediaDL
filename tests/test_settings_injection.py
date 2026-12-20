"""Regression tests for explicit settings injection into core/services."""

import ast
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class SettingsStub:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get(self, key, default=None):
        return self.values.get(key, default)


def test_core_and_services_do_not_import_settings_manager():
    source_roots = (PROJECT_ROOT / "core", PROJECT_ROOT / "services")
    for root in source_roots:
        for path in root.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    assert node.module != "managers.settings_manager", path
                elif isinstance(node, ast.Import):
                    assert all(alias.name != "managers.settings_manager" for alias in node.names), (
                        path
                    )


def test_ytdlp_cli_args_uses_injected_cookie_settings():
    from services.yt_dlp_service import get_ytdlp_cli_args

    settings = SettingsStub(
        {
            "cookies_type": "chrome",
            "proxy": "http://127.0.0.1:8080",
        }
    )
    with (
        patch(
            "services.yt_dlp_service.BinaryManager.get_binary_path",
            return_value=None,
        ) as binary_lookup,
    ):
        args = get_ytdlp_cli_args(settings)

    for runtime in ("deno", "node", "bun", "quickjs"):
        binary_lookup.assert_any_call(runtime)

    assert args[0:2] == ["--no-colors", "--no-warnings"]
    assert args[2:4] == ["--cookies-from-browser", "chrome"]
    assert args[-3:-1] == ["--proxy", "http://127.0.0.1:8080"] or [
        "--proxy", "http://127.0.0.1:8080"
    ] in [args[index:index + 2] for index in range(len(args) - 1)]



def test_custom_ytdlp_args_are_parsed_without_shell_execution():
    from services.yt_dlp_service import get_custom_ytdlp_args

    settings = SettingsStub(
        {"custom_ytdlp_args": '--retries 8 --extractor-args "youtube:player_client=web"'}
    )
    assert get_custom_ytdlp_args(settings) == [
        "--retries",
        "8",
        "--extractor-args",
        "youtube:player_client=web",
    ]


def test_malformed_custom_ytdlp_args_are_ignored():
    from services.yt_dlp_service import get_custom_ytdlp_args

    settings = SettingsStub({"custom_ytdlp_args": '--extractor-args "youtube:broken'})
    assert get_custom_ytdlp_args(settings) == []
