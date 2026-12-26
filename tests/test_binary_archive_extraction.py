"""Qt-free tests for safe FFmpeg archive extraction in BinaryManager."""

import io
import os
import stat
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from services.binary_manager import BinaryManager


class TestExtractFfmpegArchive(unittest.TestCase):
    def test_extracts_both_binaries_from_tar_xz_and_replaces_existing_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            archive_path = tmp_path / "ffmpeg.tar.xz"
            out_dir = tmp_path / "out"
            out_dir.mkdir()

            ffmpeg_name = BinaryManager.get_executable_name("ffmpeg")
            ffprobe_name = BinaryManager.get_executable_name("ffprobe")
            (out_dir / ffmpeg_name).write_bytes(b"old-ffmpeg")

            with tarfile.open(archive_path, "w:xz") as tf:
                for rel_path, payload in (
                    (f"ffmpeg-pkg/bin/{ffmpeg_name}", b"new-ffmpeg"),
                    (f"ffmpeg-pkg/bin/{ffprobe_name}", b"new-ffprobe"),
                    ("ffmpeg-pkg/README.txt", b"ignore"),
                ):
                    info = tarfile.TarInfo(rel_path)
                    info.size = len(payload)
                    tf.addfile(info, io.BytesIO(payload))

            extracted = BinaryManager.extract_ffmpeg_archive(
                str(archive_path), "tar.xz", str(out_dir)
            )

            self.assertEqual(extracted, {ffmpeg_name.lower(), ffprobe_name.lower()})
            self.assertEqual((out_dir / ffmpeg_name).read_bytes(), b"new-ffmpeg")
            self.assertEqual((out_dir / ffprobe_name).read_bytes(), b"new-ffprobe")
            self.assertFalse((out_dir / "README.txt").exists())
            if os.name != "nt":
                self.assertTrue(bool((out_dir / ffmpeg_name).stat().st_mode & stat.S_IXUSR))

    def test_extracts_both_binaries_from_zip_and_ignores_unrelated_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            archive_path = tmp_path / "ffmpeg.zip"
            out_dir = tmp_path / "out"

            ffmpeg_name = BinaryManager.get_executable_name("ffmpeg")
            ffprobe_name = BinaryManager.get_executable_name("ffprobe")

            with zipfile.ZipFile(archive_path, "w") as zf:
                zf.writestr(f"ffmpeg/bin/{ffmpeg_name}", b"zip-ffmpeg")
                zf.writestr(f"ffmpeg/bin/{ffprobe_name}", b"zip-ffprobe")
                zf.writestr("ffmpeg/LICENSE.txt", b"ignore")

            extracted = BinaryManager.extract_ffmpeg_archive(
                str(archive_path), "zip", str(out_dir)
            )

            self.assertEqual(extracted, {ffmpeg_name.lower(), ffprobe_name.lower()})
            self.assertEqual((out_dir / ffmpeg_name).read_bytes(), b"zip-ffmpeg")
            self.assertEqual((out_dir / ffprobe_name).read_bytes(), b"zip-ffprobe")
            self.assertFalse((out_dir / "LICENSE.txt").exists())

    def test_rejects_archive_missing_ffprobe(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            archive_path = tmp_path / "partial.zip"
            out_dir = tmp_path / "out"

            ffmpeg_name = BinaryManager.get_executable_name("ffmpeg")
            ffprobe_name = BinaryManager.get_executable_name("ffprobe")
            with zipfile.ZipFile(archive_path, "w") as zf:
                zf.writestr(f"ffmpeg/bin/{ffmpeg_name}", b"only-ffmpeg")

            with self.assertRaisesRegex(RuntimeError, ffprobe_name.lower()):
                BinaryManager.extract_ffmpeg_archive(
                    str(archive_path), "zip", str(out_dir)
                )

    def test_rejects_unsupported_archive_type(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaisesRegex(ValueError, "Unsupported FFmpeg archive type"):
                BinaryManager.extract_ffmpeg_archive(
                    "unused.bin", "rar", temp_dir
                )



class TestAtomicYtDlpUpdate(unittest.TestCase):
    def test_failed_download_preserves_existing_binary_and_cleans_temp_file(self):
        import subprocess
        from unittest.mock import MagicMock, patch

        with tempfile.TemporaryDirectory() as temp_dir:
            bin_dir = Path(temp_dir)
            exe_name = BinaryManager.get_executable_name("yt-dlp")
            binary_path = bin_dir / exe_name
            binary_path.write_bytes(b"working-old-binary")

            broken_response = MagicMock()
            broken_response.__enter__.return_value = broken_response
            broken_response.read.side_effect = OSError("connection reset")

            with (
                patch.object(BinaryManager, "is_auto_download_supported", return_value=True),
                patch.object(BinaryManager, "get_preferred_bin_dir", return_value=str(bin_dir)),
                patch.object(
                    BinaryManager,
                    "get_yt_dlp_download_url",
                    return_value="https://example.test/yt-dlp",
                ),
                patch(
                    "services.binary_manager.subprocess.run",
                    return_value=subprocess.CompletedProcess(
                        args=[str(binary_path), "-U"], returncode=1, stdout="", stderr="failed"
                    ),
                ),
                patch(
                    "services.binary_manager.urllib.request.urlopen",
                    return_value=broken_response,
                ),
            ):
                ok, message = BinaryManager.update_yt_dlp_binary()

            self.assertFalse(ok)
            self.assertIn("connection reset", message)
            self.assertEqual(binary_path.read_bytes(), b"working-old-binary")
            self.assertFalse(Path(f"{binary_path}.tmp").exists())

    def test_successful_download_atomically_replaces_binary(self):
        import io
        from unittest.mock import patch

        class _FakeResponse(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with tempfile.TemporaryDirectory() as temp_dir:
            bin_dir = Path(temp_dir)
            exe_name = BinaryManager.get_executable_name("yt-dlp")
            binary_path = bin_dir / exe_name

            with (
                patch.object(BinaryManager, "is_auto_download_supported", return_value=True),
                patch.object(BinaryManager, "get_preferred_bin_dir", return_value=str(bin_dir)),
                patch.object(
                    BinaryManager,
                    "get_yt_dlp_download_url",
                    return_value="https://example.test/yt-dlp",
                ),
                patch.object(BinaryManager, "get_local_version", return_value="2026.12.25"),
                patch.object(BinaryManager, "verify_binary_executable", return_value=None),
                patch(
                    "services.binary_manager.urllib.request.urlopen",
                    return_value=_FakeResponse(b"new-ytdlp-binary"),
                ),
            ):
                ok, version = BinaryManager.update_yt_dlp_binary()

            self.assertTrue(ok)
            self.assertEqual(version, "2026.12.25")
            self.assertEqual(binary_path.read_bytes(), b"new-ytdlp-binary")
            self.assertFalse(Path(f"{binary_path}.tmp").exists())
            if os.name != "nt":
                self.assertTrue(bool(binary_path.stat().st_mode & stat.S_IXUSR))

    def test_truncated_download_is_rejected_and_preserves_existing_binary(self):
        import io
        import subprocess
        from unittest.mock import patch

        class _TruncatedResponse(io.BytesIO):
            headers = {"content-length": "100"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with tempfile.TemporaryDirectory() as temp_dir:
            bin_dir = Path(temp_dir)
            exe_name = BinaryManager.get_executable_name("yt-dlp")
            binary_path = bin_dir / exe_name
            binary_path.write_bytes(b"working-old-binary")

            with (
                patch.object(BinaryManager, "is_auto_download_supported", return_value=True),
                patch.object(BinaryManager, "get_preferred_bin_dir", return_value=str(bin_dir)),
                patch.object(
                    BinaryManager,
                    "get_yt_dlp_download_url",
                    return_value="https://example.test/yt-dlp",
                ),
                patch(
                    "services.binary_manager.subprocess.run",
                    return_value=subprocess.CompletedProcess(
                        args=[str(binary_path), "-U"], returncode=1, stdout="", stderr="failed"
                    ),
                ),
                patch(
                    "services.binary_manager.urllib.request.urlopen",
                    return_value=_TruncatedResponse(b"x" * 40),
                ),
            ):
                ok, message = BinaryManager.update_yt_dlp_binary()

            self.assertFalse(ok)
            self.assertIn("Incomplete", message)
            self.assertEqual(binary_path.read_bytes(), b"working-old-binary")
            self.assertFalse(Path(f"{binary_path}.tmp").exists())

    def test_unverifiable_binary_is_rejected_and_preserves_existing_binary(self):
        import io
        import subprocess
        from unittest.mock import patch

        class _FakeResponse(io.BytesIO):
            headers = {"content-length": "10"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with tempfile.TemporaryDirectory() as temp_dir:
            bin_dir = Path(temp_dir)
            exe_name = BinaryManager.get_executable_name("yt-dlp")
            binary_path = bin_dir / exe_name
            binary_path.write_bytes(b"working-old-binary")

            with (
                patch.object(BinaryManager, "is_auto_download_supported", return_value=True),
                patch.object(BinaryManager, "get_preferred_bin_dir", return_value=str(bin_dir)),
                patch.object(
                    BinaryManager,
                    "get_yt_dlp_download_url",
                    return_value="https://example.test/yt-dlp",
                ),
                patch.object(
                    BinaryManager,
                    "verify_binary_executable",
                    side_effect=ValueError("failed validation"),
                ),
                patch(
                    "services.binary_manager.subprocess.run",
                    return_value=subprocess.CompletedProcess(
                        args=[str(binary_path), "-U"], returncode=1, stdout="", stderr="failed"
                    ),
                ),
                patch(
                    "services.binary_manager.urllib.request.urlopen",
                    return_value=_FakeResponse(b"0123456789"),
                ),
            ):
                ok, message = BinaryManager.update_yt_dlp_binary()

            self.assertFalse(ok)
            self.assertIn("failed validation", message)
            self.assertEqual(binary_path.read_bytes(), b"working-old-binary")
            self.assertFalse(Path(f"{binary_path}.tmp").exists())


if __name__ == "__main__":
    unittest.main()
