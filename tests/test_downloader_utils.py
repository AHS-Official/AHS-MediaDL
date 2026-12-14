"""Tests for yt-dlp command builder, progress parser, and dependency checks."""

from __future__ import annotations

import tempfile
import unittest

from unittest import mock

from ahs_mediadl.config import AppSettings
from ahs_mediadl.downloader import (
    build_ytdlp_command,
    check_dependencies,
    is_valid_url,
    is_video_in_playlist_url,
    is_youtube_mix_url,
    parse_ytdlp_line,
    probe_media_info,
    strip_playlist_from_url,
)
from ahs_mediadl.models import DownloadItem, DownloadOptions, PresetType, format_bytes, format_duration


class TestDownloaderUtils(unittest.TestCase):
    def test_dependencies_present(self) -> None:
        self.assertEqual(check_dependencies(), [])

    def test_url_validation(self) -> None:
        self.assertTrue(is_valid_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))
        self.assertTrue(is_valid_url("http://example.com/video.mp4"))
        self.assertFalse(is_valid_url(""))
        self.assertFalse(is_valid_url("ftp://example.com/file"))
        self.assertFalse(is_valid_url("not a url"))

    def test_build_command_video_and_audio(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = AppSettings(
                download_dir=f"{tmp}/videos",
                audio_dir=f"{tmp}/audio",
                separate_audio_dir=True,
                cookies_browser="firefox",
                speed_limit="5M",
                proxy="http://127.0.0.1:8080",
            )
            video_item = DownloadItem(
                url="https://youtu.be/test123",
                options=DownloadOptions(
                    preset=PresetType.VIDEO_1080P,
                    container="mkv",
                    subtitles=True,
                    subtitle_langs="ar,en",
                    embed_thumbnail=True,
                    embed_metadata=True,
                ),
            )
            v_cmd = build_ytdlp_command(video_item, settings)
            self.assertIn("--no-simulate", v_cmd)
            self.assertIn("bv*[height<=1080]+ba/b[height<=1080]/b", v_cmd)
            self.assertIn("mkv", v_cmd)
            self.assertIn("--embed-subs", v_cmd)
            self.assertIn("--cookies-from-browser", v_cmd)
            self.assertIn("firefox", v_cmd)
            self.assertIn("--limit-rate", v_cmd)
            self.assertIn("5M", v_cmd)
            self.assertIn(f"{tmp}/videos", v_cmd)

            audio_item = DownloadItem(
                url="https://youtu.be/audio123",
                options=DownloadOptions(preset=PresetType.AUDIO_MP3),
            )
            a_cmd = build_ytdlp_command(audio_item, settings)
            self.assertIn("--audio-format", a_cmd)
            self.assertIn("mp3", a_cmd)
            self.assertIn(f"{tmp}/audio", a_cmd)

    def test_video_lower_presets_and_dynamic_best_audio(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for preset, height in (
                (PresetType.VIDEO_360P, 360),
                (PresetType.VIDEO_240P, 240),
                (PresetType.VIDEO_144P, 144),
            ):
                settings = AppSettings(download_dir=tmp)
                item = DownloadItem(url="https://youtu.be/v", options=DownloadOptions(preset=preset))
                cmd = build_ytdlp_command(item, settings)
                self.assertIn(f"bv*[height<={height}]+ba/b[height<={height}]/b", cmd)

            for fmt in ("mp3", "m4a", "opus"):
                settings = AppSettings(download_dir=tmp, default_audio_format=fmt)
                item = DownloadItem(url="https://youtu.be/a", options=DownloadOptions(preset=PresetType.BEST_AUDIO))
                cmd = build_ytdlp_command(item, settings)
                self.assertIn("ba/b[height<=480]/b", cmd)
                self.assertIn("--audio-format", cmd)
                self.assertIn(fmt, cmd)
                if fmt == "mp3":
                    self.assertIn("--audio-quality", cmd)
                    self.assertIn("0", cmd)

            # Per-playlist audio format override on BEST_AUDIO
            pl_audio_m4a = DownloadItem(
                url="https://youtu.be/a",
                options=DownloadOptions(preset=PresetType.BEST_AUDIO, container="m4a"),
            )
            pl_cmd = build_ytdlp_command(pl_audio_m4a, AppSettings(download_dir=tmp, default_audio_format="mp3"))
            self.assertEqual(pl_cmd[pl_cmd.index("--audio-format") + 1], "m4a")

            pl_audio_orig = DownloadItem(
                url="https://youtu.be/a",
                options=DownloadOptions(preset=PresetType.BEST_AUDIO, container="auto"),
            )
            orig_cmd = build_ytdlp_command(pl_audio_orig, AppSettings(download_dir=tmp))
            self.assertIn("ba/b[height<=480]/b", orig_cmd)
            self.assertNotIn("--audio-format", orig_cmd)

    def test_js_runtime_and_network_safety_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = AppSettings(download_dir=tmp)
            item = DownloadItem(url="https://youtu.be/v", options=DownloadOptions(preset=PresetType.AUDIO_MP3))
            with mock.patch("ahs_mediadl.downloader.shutil.which", side_effect=lambda b: "/usr/bin/node" if b == "node" else None), \
                 mock.patch("ahs_mediadl.downloader.importlib.util.find_spec", return_value=None):
                cmd = build_ytdlp_command(item, settings)
                self.assertEqual(cmd[cmd.index("--js-runtimes") + 1], "node")
                self.assertEqual(cmd[cmd.index("--remote-components") + 1], "ejs:github")
                self.assertEqual(cmd[cmd.index("--socket-timeout") + 1], "30")
                self.assertEqual(cmd[cmd.index("--retries") + 1], "3")
                self.assertEqual(cmd[cmd.index("--fragment-retries") + 1], "5")

    def test_legacy_audio_preset_migration(self) -> None:
        s = AppSettings(default_preset="opus", default_audio_format="invalid")
        self.assertEqual(s.default_preset, "best_audio")
        self.assertEqual(s.default_audio_format, "mp3")

    def test_audio_and_video_subtitle_options(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Audio defaults to lrc subtitle conversion and never embeds subs
            settings = AppSettings(download_dir=tmp)
            audio_item = DownloadItem(
                url="https://youtu.be/song",
                options=DownloadOptions(preset=PresetType.BEST_AUDIO, subtitles=True),
            )
            a_cmd = build_ytdlp_command(audio_item, settings)
            self.assertIn("--write-subs", a_cmd)
            self.assertNotIn("--write-auto-subs", a_cmd)
            self.assertIn("--convert-subs", a_cmd)
            self.assertEqual(a_cmd[a_cmd.index("--convert-subs") + 1], "lrc")
            self.assertNotIn("--embed-subs", a_cmd)

            # Audio with resolved original auto-caption enables --write-auto-subs safely
            audio_auto_item = DownloadItem(
                url="https://youtu.be/song",
                options=DownloadOptions(
                    preset=PresetType.BEST_AUDIO,
                    subtitles=True,
                    resolved_manual_subs=[],
                    resolved_auto_subs=["ar-orig"],
                ),
            )
            aa_cmd = build_ytdlp_command(audio_auto_item, settings)
            self.assertIn("--write-auto-subs", aa_cmd)
            self.assertNotIn("--write-subs", aa_cmd)

            # Custom separate audio subtitle format when embed_audio_lyrics is disabled
            settings_srt = AppSettings(
                download_dir=tmp,
                embed_audio_lyrics=False,
                audio_subtitle_format="srt",
            )
            a_cmd_srt = build_ytdlp_command(audio_item, settings_srt)
            self.assertEqual(a_cmd_srt[a_cmd_srt.index("--convert-subs") + 1], "srt")

            # Even if audio_subtitle_format is srt, embed_audio_lyrics=True forces LRC for embedding
            settings_embed = AppSettings(
                download_dir=tmp,
                embed_audio_lyrics=True,
                audio_subtitle_format="srt",
            )
            a_cmd_embed = build_ytdlp_command(audio_item, settings_embed)
            self.assertEqual(a_cmd_embed[a_cmd_embed.index("--convert-subs") + 1], "lrc")

            # Custom audio-only format from FormatDialog
            custom_audio = DownloadItem(
                url="https://youtu.be/song2",
                options=DownloadOptions(
                    preset=PresetType.CUSTOM,
                    custom_format="251",
                    container="auto",
                    subtitles=True,
                    audio_only=True,
                ),
            )
            ca_cmd = build_ytdlp_command(custom_audio, settings)
            self.assertIn("--convert-subs", ca_cmd)
            self.assertEqual(ca_cmd[ca_cmd.index("--convert-subs") + 1], "lrc")
            self.assertNotIn("--embed-subs", ca_cmd)

            # Video defaults to embed_subtitles=True even with container="auto"
            video_item = DownloadItem(
                url="https://youtu.be/vid",
                options=DownloadOptions(preset=PresetType.BEST_VIDEO, container="auto", subtitles=True),
            )
            v_embed_cmd = build_ytdlp_command(video_item, settings)
            self.assertIn("--embed-subs", v_embed_cmd)
            self.assertNotIn("--convert-subs", v_embed_cmd)

            # Video with embed_subtitles=False uses video_subtitle_format (default srt)
            settings_ext = AppSettings(download_dir=tmp, embed_subtitles=False, video_subtitle_format="vtt")
            v_ext_cmd = build_ytdlp_command(video_item, settings_ext)
            self.assertNotIn("--embed-subs", v_ext_cmd)
            self.assertEqual(v_ext_cmd[v_ext_cmd.index("--convert-subs") + 1], "vtt")

            # Per-item override from FormatDialog
            video_override = DownloadItem(
                url="https://youtu.be/vid2",
                options=DownloadOptions(
                    preset=PresetType.CUSTOM,
                    container="mp4",
                    subtitles=True,
                    embed_subtitles=False,
                ),
            )
            vo_cmd = build_ytdlp_command(video_override, settings)
            self.assertNotIn("--embed-subs", vo_cmd)
            self.assertEqual(vo_cmd[vo_cmd.index("--convert-subs") + 1], "srt")

            # Custom audio containers (mp3, m4a, opus) from FormatDialog
            for fmt in ("mp3", "m4a", "opus"):
                c_item = DownloadItem(
                    url="https://youtu.be/audio_custom",
                    options=DownloadOptions(
                        preset=PresetType.CUSTOM,
                        custom_format="251",
                        container=fmt,
                        audio_only=True,
                    ),
                )
                c_cmd = build_ytdlp_command(c_item, settings)
                self.assertIn("-x", c_cmd)
                self.assertIn("--audio-format", c_cmd)
                self.assertEqual(c_cmd[c_cmd.index("--audio-format") + 1], fmt)
                if fmt == "mp3":
                    self.assertEqual(c_cmd[c_cmd.index("--audio-quality") + 1], "0")

    def test_playlist_url_detection_and_strip(self) -> None:
        self.assertTrue(is_youtube_mix_url("https://www.youtube.com/watch?v=abc&list=RDabc123&start_radio=1"))
        self.assertTrue(is_youtube_mix_url("https://music.youtube.com/playlist?list=RDCLAK5uy_xyz"))
        self.assertFalse(is_youtube_mix_url("https://www.youtube.com/playlist?list=PL123456"))
        self.assertFalse(is_youtube_mix_url("https://www.youtube.com/playlist?list=OLAK5uy_123"))

        self.assertTrue(is_video_in_playlist_url("https://www.youtube.com/watch?v=abc&list=PL123&index=2"))
        self.assertTrue(is_video_in_playlist_url("https://youtu.be/abc123?list=RDabc123"))
        self.assertFalse(is_video_in_playlist_url("https://www.youtube.com/playlist?list=PL123"))
        self.assertFalse(is_video_in_playlist_url("https://www.youtube.com/watch?v=abc"))

        stripped = strip_playlist_from_url("https://www.youtube.com/watch?v=abc&list=PL123&index=4&t=30")
        self.assertIn("v=abc", stripped)
        self.assertIn("t=30", stripped)
        self.assertNotIn("list=", stripped)
        self.assertNotIn("index=", stripped)

    def test_probe_mix_limit_and_unavailable_filtering(self) -> None:
        captured_opts: list[dict] = []

        class FakeYDL:
            def __init__(self, opts: dict) -> None:
                captured_opts.append(opts)

            def __enter__(self) -> "FakeYDL":
                return self

            def __exit__(self, *args: object) -> None:
                pass

            def extract_info(self, url: str, download: bool = False) -> dict:
                return {
                    "_type": "playlist",
                    "title": "Test Playlist",
                    "entries": [
                        {"id": "vid1", "url": "vid1", "title": "Valid One", "duration": 120, "ie_key": "Youtube"},
                        {"id": "vid2", "url": "vid2", "title": "[Deleted video]", "ie_key": "Youtube"},
                        {"id": "vid3", "url": "vid3", "title": "[Private video]", "ie_key": "Youtube"},
                        {"id": "vid4", "url": "vid4", "title": "Locked", "availability": "private", "ie_key": "Youtube"},
                        {"id": "vid5", "url": "vid5", "title": "Valid Two", "duration": 90, "ie_key": "Youtube"},
                    ],
                }

        settings = AppSettings(mix_limit_preset="100")
        with mock.patch("ahs_mediadl.downloader.yt_dlp.YoutubeDL", FakeYDL):
            mix_info = probe_media_info("https://www.youtube.com/watch?v=vid1&list=RDvid1", settings)
            self.assertEqual(captured_opts[-1].get("playlistend"), 100)
            self.assertEqual([e.title for e in mix_info.entries], ["Valid One", "Valid Two"])
            self.assertEqual([e.index for e in mix_info.entries], [1, 2])

            user_pl_info = probe_media_info("https://www.youtube.com/playlist?list=PLabcdef", settings)
            self.assertNotIn("playlistend", captured_opts[-1])
            self.assertEqual(len(user_pl_info.entries), 2)

    def test_parse_progress_lines(self) -> None:
        p = parse_ytdlp_line("__PROGRESS__downloading|5242880|10485760|NA|2097152.0|125")
        self.assertIsNotNone(p)
        assert p is not None
        self.assertEqual(p.kind, "progress")
        self.assertEqual(p.downloaded_bytes, 5242880)
        self.assertEqual(p.total_bytes, 10485760)
        self.assertEqual(p.speed, "2.0 MB/s")
        self.assertEqual(p.eta, "02:05")

        pp = parse_ytdlp_line("__POSTPROCESS__started|Merger")
        self.assertIsNotNone(pp)
        assert pp is not None
        self.assertEqual(pp.kind, "postprocess")
        self.assertEqual(pp.postprocessor, "Merger")

        fp = parse_ytdlp_line("__FILEPATH__/tmp/My Video.mp4")
        self.assertIsNotNone(fp)
        assert fp is not None
        self.assertEqual(fp.kind, "filepath")
        self.assertEqual(fp.filepath, "/tmp/My Video.mp4")

        self.assertIsNone(parse_ytdlp_line("random log output"))

    def test_format_helpers(self) -> None:
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(1536), "1.5 KB")
        self.assertEqual(format_duration(65), "01:05")
        self.assertEqual(format_duration(3661), "1:01:01")


if __name__ == "__main__":
    unittest.main()
