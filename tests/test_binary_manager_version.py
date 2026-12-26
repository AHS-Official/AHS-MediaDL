"""Tests for shared local executable version probing."""

import subprocess
import unittest
from unittest.mock import patch

from services.binary_manager import BinaryManager


class TestBinaryManagerVersionProbe(unittest.TestCase):
    def test_runtime_version_uses_shared_probe_and_keeps_its_output_limit(self):
        result = type(
            "ProcessResult",
            (),
            {"stdout": "Deno " + "x" * 140 + "\nsecond line", "stderr": ""},
        )()
        with patch("services.binary_manager.subprocess.run", return_value=result) as run:
            version = BinaryManager._runtime_version("/usr/bin/deno")

        self.assertEqual(version, ("Deno " + "x" * 140)[:120])
        run.assert_called_once_with(
            ["/usr/bin/deno", "--version"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
            creationflags=0,
        )

    def test_runtime_version_returns_unknown_when_probe_fails(self):
        with patch(
            "services.binary_manager.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="deno", timeout=2),
        ):
            self.assertEqual(BinaryManager._runtime_version("/usr/bin/deno"), "unknown")

    def test_local_tool_versions_keep_tool_specific_normalization(self):
        results = [
            type("ProcessResult", (), {"stdout": "2026.12.01\n", "stderr": ""})(),
            type(
                "ProcessResult",
                (),
                {"stdout": "ffmpeg version 7.1.1 Copyright (c) FFmpeg", "stderr": ""},
            )(),
            type(
                "ProcessResult",
                (),
                {"stdout": "ffprobe version 7.1.1 Copyright (c) FFmpeg", "stderr": ""},
            )(),
        ]
        with (
            patch.object(
                BinaryManager,
                "get_binary_path",
                side_effect=["/usr/bin/yt-dlp", "/usr/bin/ffmpeg", "/usr/bin/ffprobe"],
            ),
            patch("services.binary_manager.os.path.exists", return_value=True),
            patch("services.binary_manager.subprocess.run", side_effect=results) as run,
        ):
            self.assertEqual(BinaryManager.get_local_version("yt-dlp"), "2026.12.01")
            self.assertEqual(BinaryManager.get_local_version("ffmpeg"), "7.1.1")
            self.assertEqual(BinaryManager.get_local_version("ffprobe"), "7.1.1")

        self.assertEqual(run.call_count, 3)
        self.assertTrue(all(call.kwargs["timeout"] == 4 for call in run.call_args_list))


if __name__ == "__main__":
    unittest.main()
