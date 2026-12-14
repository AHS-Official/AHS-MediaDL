from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

from ahs_mediadl.services.tool_installer import ToolArtifact, ToolInstallError, ToolInstaller
from ahs_mediadl.services.tools_manager import ToolsManager


class MemoryResponse(io.BytesIO):
    def __init__(self, payload: bytes, headers: dict[str, str] | None = None):
        super().__init__(payload)
        self.headers = headers or {"Content-Length": str(len(payload))}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()
        return False


class MappingOpener:
    def __init__(self, responses: dict[str, bytes]):
        self.responses = responses
        self.calls: list[str] = []

    def __call__(self, request, timeout=0):
        url = request.full_url
        self.calls.append(url)
        if url not in self.responses:
            raise OSError(f"Unexpected URL: {url}")
        payload = self.responses[url]
        return MemoryResponse(payload)


class ToolInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.manager = ToolsManager(self.root / "bin")

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def _wheel_bytes(version: str) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as wheel:
            wheel.writestr("yt_dlp/__init__.py", "from . import version\n")
            wheel.writestr("yt_dlp/version.py", f"__version__ = {version!r}\n")
            wheel.writestr(
                "yt_dlp/__main__.py",
                "from .version import __version__\n"
                "def main():\n    print(__version__)\n"
                "if __name__ == '__main__':\n    main()\n",
            )
            wheel.writestr(
                f"yt_dlp-{version}.dist-info/METADATA",
                f"Metadata-Version: 2.1\nName: yt-dlp\nVersion: {version}\n",
            )
        return buffer.getvalue()

    @staticmethod
    def _ejs_wheel_bytes(version: str) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as wheel:
            wheel.writestr("yt_dlp_ejs/__init__.py", "EJS_BUNDLE = True\n")
            wheel.writestr(
                f"yt_dlp_ejs-{version}.dist-info/METADATA",
                f"Metadata-Version: 2.1\nName: yt-dlp-ejs\nVersion: {version}\n",
            )
        return buffer.getvalue()

    @staticmethod
    def _pypi_package_payload(package: str, version: str, wheel: bytes) -> bytes:
        normalized = package.replace("-", "_")
        filename = f"{normalized}-{version}-py3-none-any.whl"
        return json.dumps({
            "info": {"name": package, "version": version},
            "urls": [{
                "filename": filename,
                "url": f"https://files.pythonhosted.org/packages/{package}.whl",
                "size": len(wheel),
                "packagetype": "bdist_wheel",
                "digests": {"sha256": hashlib.sha256(wheel).hexdigest()},
            }],
        }).encode()

    @staticmethod
    def _ffmpeg_archive_bytes() -> bytes:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:xz") as archive:
            for name, label in (("ffmpeg", "ffmpeg"), ("ffprobe", "ffprobe")):
                payload = (
                    "#!/bin/sh\n"
                    f"printf '{label} version n9.0.2-47-gb204e94e90\\n'\n"
                ).encode("utf-8")
                info = tarfile.TarInfo(f"ffmpeg-build/bin/{name}")
                info.mode = 0o755
                info.size = len(payload)
                archive.addfile(info, io.BytesIO(payload))
        return buffer.getvalue()

    def test_download_is_forbidden_without_explicit_approval(self):
        opener = MappingOpener({})
        installer = ToolInstaller(self.manager, opener=opener)
        artifact = ToolArtifact(
            "yt-dlp", "2026.11.20", "yt-dlp.whl", "https://files.pythonhosted.org/test.whl",
            10, "0" * 64, "wheel", "https://pypi.org/pypi/yt-dlp/json",
        )
        with self.assertRaises(PermissionError):
            installer.install_managed(artifact, approved=False)
        self.assertEqual(opener.calls, [])

    def test_latest_ytdlp_fetches_matching_ejs_companion_from_official_pypi(self):
        version = "2026.11.20"
        ejs_version = "0.8.0"
        wheel = self._wheel_bytes(version)
        ejs_wheel = self._ejs_wheel_bytes(ejs_version)
        ejs_json_url = f"https://pypi.org/pypi/yt-dlp-ejs/{ejs_version}/json"
        main_json_url = f"https://pypi.org/pypi/yt-dlp/{version}/json"
        latest_payload = {
            "info": {
                "version": version,
                "requires_dist": ["yt-dlp-ejs==0.8.0; extra == 'default'"],
            },
        }
        opener = MappingOpener({
            ToolInstaller.PYPI_JSON: json.dumps(latest_payload).encode(),
            main_json_url: self._pypi_package_payload("yt-dlp", version, wheel),
            ejs_json_url: self._pypi_package_payload("yt-dlp-ejs", ejs_version, ejs_wheel),
        })
        artifact = ToolInstaller(self.manager, opener=opener).latest_ytdlp()
        self.assertEqual(artifact.version, version)
        self.assertEqual(len(artifact.python_dependencies), 1)
        self.assertEqual(artifact.python_dependencies[0].tool, "yt-dlp-ejs")
        self.assertEqual(artifact.python_dependencies[0].version, ejs_version)
        self.assertIn(ejs_json_url, opener.calls)

    def test_latest_ytdlp_refuses_unpinned_ejs_dependency(self):
        version = "2026.11.20"
        payload = {"info": {"version": version, "requires_dist": ["yt-dlp-ejs>=0.7"]}}
        opener = MappingOpener({ToolInstaller.PYPI_JSON: json.dumps(payload).encode()})
        with self.assertRaisesRegex(ToolInstallError, "does not identify its matching yt-dlp-ejs"):
            ToolInstaller(self.manager, opener=opener).latest_ytdlp()

    def test_latest_ffmpeg_uses_stable_lgpl_linux_asset_and_checksum(self):
        archive_name = "ffmpeg-n9.0.2-47-gb204e94e90-linux64-lgpl-9.0.tar.xz"
        archive_url = f"https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest/{archive_name}"
        checksum_url = "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest/checksums.sha256"
        digest = "a" * 64
        release = {
            "assets": [
                {"name": archive_name, "browser_download_url": archive_url, "size": 100},
                {"name": "checksums.sha256", "browser_download_url": checksum_url, "size": 120},
            ]
        }
        opener = MappingOpener({
            ToolInstaller.FFMPEG_RELEASES_API: json.dumps(release).encode(),
            checksum_url: f"{digest}  {archive_name}\n".encode(),
        })
        artifact = ToolInstaller(self.manager, opener=opener).latest_ffmpeg()
        self.assertEqual(artifact.version, "n9.0.2-47-gb204e94e90")
        self.assertEqual(artifact.sha256, digest)
        self.assertEqual(artifact.filename, archive_name)

    def test_managed_ytdlp_wheel_installs_private_module_and_versioned_launcher(self):
        version = "2026.11.20"
        wheel = self._wheel_bytes(version)
        url = "https://files.pythonhosted.org/packages/yt_dlp.whl"
        opener = MappingOpener({url: wheel})
        installer = ToolInstaller(
            self.manager, opener=opener, python_executable=sys.executable
        )
        artifact = ToolArtifact(
            "yt-dlp", version, "yt_dlp-2026.11.20-py3-none-any.whl", url,
            len(wheel), hashlib.sha256(wheel).hexdigest(), "wheel", ToolInstaller.PYPI_JSON,
        )
        installed = installer.install_managed(artifact, approved=True)
        self.assertEqual(installed, str((self.root / "bin" / "yt-dlp")))
        self.assertTrue(os.access(installed, os.X_OK))
        info = self.manager.find_tool("yt-dlp", preference="managed")
        self.assertTrue(info.available)
        self.assertEqual(info.version, version)
        self.manager.set_preferences(yt_dlp="managed")
        module = self.manager.load_ytdlp_module()
        self.assertEqual(module.version.__version__, version)
        self.assertIn(str(self.manager.managed_python_dir), module.__file__)

    def test_managed_ytdlp_launcher_supports_python_path_with_spaces_and_unicode(self):
        version = "2026.11.20"
        wheel = self._wheel_bytes(version)
        url = "https://files.pythonhosted.org/packages/yt-dlp-path-space.whl"
        python_dir = self.root / "python runtime مساحة"
        python_dir.mkdir()
        python_executable = python_dir / "python3"
        python_executable.symlink_to(sys.executable)
        installer = ToolInstaller(
            self.manager,
            opener=MappingOpener({url: wheel}),
            python_executable=str(python_executable),
        )
        artifact = ToolArtifact(
            "yt-dlp", version, "yt_dlp-2026.11.20-py3-none-any.whl", url,
            len(wheel), hashlib.sha256(wheel).hexdigest(), "wheel", ToolInstaller.PYPI_JSON,
        )

        installed = installer.install_managed(artifact, approved=True)
        result = subprocess.run(
            [installed, "--version"], capture_output=True, text=True, timeout=15, check=False
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), version)
        self.assertTrue(Path(installed).read_text(encoding="utf-8").startswith("#!/bin/sh\n"))

    def test_managed_ytdlp_install_includes_exact_ejs_companion(self):
        version = "2026.11.20"
        ejs_version = "0.8.0"
        main_wheel = self._wheel_bytes(version)
        ejs_wheel = self._ejs_wheel_bytes(ejs_version)
        main_url = "https://files.pythonhosted.org/packages/yt-dlp.whl"
        ejs_url = "https://files.pythonhosted.org/packages/yt-dlp-ejs.whl"
        ejs_artifact = ToolArtifact(
            "yt-dlp-ejs", ejs_version, "yt_dlp_ejs-0.8.0-py3-none-any.whl", ejs_url,
            len(ejs_wheel), hashlib.sha256(ejs_wheel).hexdigest(), "wheel",
            "https://pypi.org/pypi/yt-dlp-ejs/0.8.0/json",
        )
        artifact = ToolArtifact(
            "yt-dlp", version, "yt_dlp-2026.11.20-py3-none-any.whl", main_url,
            len(main_wheel), hashlib.sha256(main_wheel).hexdigest(), "wheel", ToolInstaller.PYPI_JSON,
            python_dependencies=(ejs_artifact,),
        )
        installer = ToolInstaller(
            self.manager,
            opener=MappingOpener({main_url: main_wheel, ejs_url: ejs_wheel}),
            python_executable=sys.executable,
        )
        installed = installer.install_managed(artifact, approved=True)
        self.assertTrue(Path(installed).exists())
        self.assertTrue((self.manager.managed_python_dir / "yt_dlp_ejs" / "__init__.py").exists())
        self.manager.set_preferences(yt_dlp="managed")
        self.assertEqual(self.manager.ytdlp_ejs_version(), ejs_version)

    def test_managed_ytdlp_rejects_mismatched_ejs_companion_and_rolls_back(self):
        version = "2026.11.20"
        main_wheel = self._wheel_bytes(version)
        ejs_wheel = self._ejs_wheel_bytes("0.7.0")
        main_url = "https://files.pythonhosted.org/packages/yt-dlp-bad.whl"
        ejs_url = "https://files.pythonhosted.org/packages/yt-dlp-ejs-bad.whl"
        ejs_artifact = ToolArtifact(
            "yt-dlp-ejs", "0.8.0", "yt_dlp_ejs-0.8.0-py3-none-any.whl", ejs_url,
            len(ejs_wheel), hashlib.sha256(ejs_wheel).hexdigest(), "wheel",
            "https://pypi.org/pypi/yt-dlp-ejs/0.8.0/json",
        )
        artifact = ToolArtifact(
            "yt-dlp", version, "yt_dlp-2026.11.20-py3-none-any.whl", main_url,
            len(main_wheel), hashlib.sha256(main_wheel).hexdigest(), "wheel", ToolInstaller.PYPI_JSON,
            python_dependencies=(ejs_artifact,),
        )
        installer = ToolInstaller(
            self.manager, opener=MappingOpener({main_url: main_wheel, ejs_url: ejs_wheel}),
            python_executable=sys.executable,
        )
        with self.assertRaisesRegex(ToolInstallError, "does not match"):
            installer.install_managed(artifact, approved=True)
        self.assertFalse(self.manager.managed_python_dir.exists())
        self.assertFalse((self.root / "bin" / "yt-dlp").exists())

    def test_managed_ffmpeg_archive_installs_matching_ffmpeg_and_ffprobe(self):
        archive = self._ffmpeg_archive_bytes()
        url = "https://github.com/ffmpeg-builds/example.tar.xz"
        opener = MappingOpener({url: archive})
        installer = ToolInstaller(self.manager, opener=opener)
        artifact = ToolArtifact(
            "ffmpeg", "n9.0.2-47-gb204e94e90", "ffmpeg.tar.xz", url,
            len(archive), hashlib.sha256(archive).hexdigest(), "tar.xz", ToolInstaller.FFMPEG_BUILDS_REPOSITORY,
        )
        installed = installer.install_managed(artifact, approved=True)
        self.assertEqual(installed, str(self.root / "bin" / "ffmpeg"))
        info = self.manager.find_tool("ffmpeg", preference="managed")
        self.assertTrue(info.available)
        self.assertTrue(info.companion_path)
        self.assertIn("9.0.2", info.version)

    def test_managed_ffmpeg_rejects_mismatched_ffprobe_versions(self):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:xz") as archive:
            for name, version in (("ffmpeg", "n9.0.2-47-gb204e94e90"), ("ffprobe", "n8.1.3-34-ga35157abb9")):
                payload = f"#!/bin/sh\nprintf '{name} version {version}\\n'\n".encode("utf-8")
                info = tarfile.TarInfo(f"ffmpeg-build/bin/{name}")
                info.mode = 0o755
                info.size = len(payload)
                archive.addfile(info, io.BytesIO(payload))
        archive_bytes = buffer.getvalue()
        url = "https://github.com/ffmpeg-builds/mismatched.tar.xz"
        installer = ToolInstaller(self.manager, opener=MappingOpener({url: archive_bytes}))
        artifact = ToolArtifact(
            "ffmpeg", "n9.0.2-47-gb204e94e90", "mismatched.tar.xz", url,
            len(archive_bytes), hashlib.sha256(archive_bytes).hexdigest(),
            "tar.xz", ToolInstaller.FFMPEG_BUILDS_REPOSITORY,
        )
        with self.assertRaisesRegex(ToolInstallError, "mismatched ffmpeg and ffprobe"):
            installer.install_managed(artifact, approved=True)
        self.assertFalse((self.root / "bin" / "ffmpeg").exists())
        self.assertFalse((self.root / "bin" / "ffprobe").exists())

    def test_checksum_failure_never_replaces_existing_managed_ytdlp(self):
        version = "2026.11.20"
        wheel = self._wheel_bytes(version)
        url = "https://files.pythonhosted.org/packages/yt_dlp.whl"
        installer = ToolInstaller(self.manager, opener=MappingOpener({url: wheel}))
        artifact = ToolArtifact(
            "yt-dlp", version, "yt_dlp.whl", url, len(wheel), "0" * 64,
            "wheel", ToolInstaller.PYPI_JSON,
        )
        with self.assertRaises(ToolInstallError):
            installer.install_managed(artifact, approved=True)
        self.assertFalse((self.root / "bin" / "yt-dlp").exists())
        self.assertFalse(self.manager.managed_python_dir.exists())

    def test_cancelled_download_does_not_leave_partial_managed_install(self):
        class Cancelled:
            def is_set(self):
                return True

        payload = b"wheel bytes"
        url = "https://files.pythonhosted.org/packages/cancel.whl"
        opener = MappingOpener({url: payload})
        installer = ToolInstaller(self.manager, opener=opener)
        artifact = ToolArtifact(
            "yt-dlp", "2026.11.20", "cancel.whl", url, len(payload), hashlib.sha256(payload).hexdigest(),
            "wheel", ToolInstaller.PYPI_JSON,
        )
        with self.assertRaises(ToolInstallError):
            installer.install_managed(artifact, approved=True, cancel_event=Cancelled())
        self.assertFalse((self.root / "bin" / "yt-dlp").exists())


if __name__ == "__main__":
    unittest.main()
