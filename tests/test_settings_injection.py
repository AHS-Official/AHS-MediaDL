"""Regression tests for explicit settings injection into core/services."""

import ast
from pathlib import Path
from unittest.mock import patch

import pytest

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
                    assert all(alias.name != "managers.settings_manager" for alias in node.names), path


def test_ytdlp_cli_args_uses_injected_cookie_settings():
    pytest.importorskip("PyQt6")
    from services.yt_dlp_service import get_ytdlp_cli_args

    settings = SettingsStub({"cookies_type": "chrome"})
    with (
        patch(
            "services.yt_dlp_service.BinaryManager.get_binary_path",
            return_value=None,
        ) as binary_lookup,
        patch("services.yt_dlp_service.shutil.which", return_value=None),
    ):
        args = get_ytdlp_cli_args(settings)

    for runtime in ("deno", "node", "bun", "quickjs"):
        binary_lookup.assert_any_call(runtime)

    assert args[0:2] == ["--no-colors", "--no-warnings"]
    assert args[2:4] == ["--cookies-from-browser", "chrome"]
