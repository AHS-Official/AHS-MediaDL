"""Tests for embedding subtitle lyrics into audio metadata."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mutagen.id3 import ID3, SYLT, USLT

from core.audio_lyrics import (
    ass_to_lrc,
    find_companion_subtitles,
    parse_lrc_entries,
    process_audio_lyrics,
    srt_vtt_to_lrc,
)
from core.ffmpeg_handler import process_download_post_processing


class SettingsStub:
    def __init__(self, values: dict | None = None) -> None:
        self.values = values or {}

    def get(self, key: str, default=None):
        return self.values.get(key, default)


class TestAudioLyrics(unittest.TestCase):
    def test_parse_lrc_entries_and_timestamped_formats(self) -> None:
        entries = parse_lrc_entries(
            "[00:12.50][01:05.00] Chorus\n[00:02.10] Intro\n"
        )
        self.assertEqual(
            entries,
            [("Intro", 2100), ("Chorus", 12500), ("Chorus", 65000)],
        )
        self.assertEqual(
            srt_vtt_to_lrc(
                "WEBVTT\n\n00:00:05.200 --> 00:00:08.000\n<i>Hello World</i>\n"
            ),
            "[00:05.20] Hello World",
        )
        self.assertEqual(
            ass_to_lrc(
                "[Events]\n"
                "Dialogue: 0,0:00:02.50,0:00:04.00,Default,,0,0,0,,{\\an8}Hello\\Nworld"
            ),
            "[00:02.50] Hello world",
        )

    def test_find_companion_subtitles_uses_language_priority(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "Song [Official Video].mp3"
            audio.write_bytes(b"audio")
            english = root / "Song [Official Video].en.lrc"
            arabic = root / "Song [Official Video].ar.lrc"
            unrelated = root / "Song [Official Video] Remix.ar.lrc"
            for path in (english, arabic, unrelated):
                path.write_text("[00:01.00] lyric\n", encoding="utf-8")

            self.assertEqual(
                find_companion_subtitles(audio, preferred_langs=["ar", "en"]),
                [arabic, english],
            )

    def test_mp3_embedding_writes_unsynchronized_and_synchronized_lyrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "track.mp3"
            audio.write_bytes(b"fake audio payload")
            sidecar = Path(tmp) / "track.ar.lrc"
            sidecar.write_text(
                "[00:00.10] First line\n[00:01.20] Second line\n",
                encoding="utf-8",
            )

            self.assertTrue(process_audio_lyrics(audio, preferred_langs=["ar"]))
            self.assertFalse(sidecar.exists())
            tags = ID3(str(audio))
            self.assertEqual(tags.getall("USLT")[0].lang, "ara")
            self.assertIn("First line", tags.getall("USLT")[0].text)
            self.assertIsInstance(tags.getall("SYLT")[0], SYLT)
            self.assertEqual(
                tags.getall("SYLT")[0].text,
                [("First line", 100), ("Second line", 1200)],
            )

    def test_failed_embedding_keeps_companion_subtitle_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "track.mp3"
            audio.write_bytes(b"audio")
            sidecar = Path(tmp) / "track.en.lrc"
            sidecar.write_text("[00:00.10] line\n", encoding="utf-8")

            failing_embedder = mock.Mock(side_effect=OSError("tag write failed"))
            with mock.patch.dict(
                "core.audio_lyrics._EMBEDDERS",
                {".mp3": failing_embedder},
            ):
                self.assertFalse(process_audio_lyrics(audio))
            self.assertTrue(sidecar.exists())

    def test_post_processing_embeds_lyrics_when_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "track.mp3"
            audio.write_bytes(b"audio")
            (Path(tmp) / "track.ar.lrc").write_text(
                "[00:00.10] lyric\n",
                encoding="utf-8",
            )
            options = {
                "audio_format": "mp3",
                "embed_audio_lyrics": True,
                "subtitle_tracks": [{"language": "ar", "kind": "manual"}],
            }
            with (
                mock.patch("core.ffmpeg_handler.get_ffprobe_path", return_value=None),
                mock.patch(
                    "core.ffmpeg_handler._convert_and_extract_audio",
                    return_value=str(audio),
                ),
                mock.patch(
                    "core.audio_lyrics.process_audio_lyrics",
                    return_value=True,
                ) as embed,
            ):
                result = process_download_post_processing(
                    None,
                    str(audio),
                    "ar",
                    "audio:bestaudio:mp3:128",
                    settings=SettingsStub(),
                    options=options,
                )

            self.assertEqual(result, str(audio))
            embed.assert_called_once()
            self.assertEqual(embed.call_args.kwargs["preferred_langs"][0], "ar")

    def test_post_processing_respects_disabled_lyrics_embedding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "track.mp3"
            audio.write_bytes(b"audio")
            with (
                mock.patch("core.ffmpeg_handler.get_ffprobe_path", return_value=None),
                mock.patch(
                    "core.ffmpeg_handler._convert_and_extract_audio",
                    return_value=str(audio),
                ),
                mock.patch("core.audio_lyrics.process_audio_lyrics") as embed,
            ):
                process_download_post_processing(
                    None,
                    str(audio),
                    None,
                    "audio:bestaudio:mp3:128",
                    settings=SettingsStub({"embed_audio_sub": True}),
                    options={"embed_audio_lyrics": False},
                )
            embed.assert_not_called()

    def test_global_audio_lyrics_preference_is_used_as_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "track.mp3"
            audio.write_bytes(b"audio")
            with (
                mock.patch("core.ffmpeg_handler.get_ffprobe_path", return_value=None),
                mock.patch(
                    "core.ffmpeg_handler._convert_and_extract_audio",
                    return_value=str(audio),
                ),
                mock.patch("core.audio_lyrics.process_audio_lyrics") as embed,
            ):
                process_download_post_processing(
                    None,
                    str(audio),
                    None,
                    "audio:bestaudio:mp3:128",
                    settings=SettingsStub({"embed_audio_sub": False}),
                    options={},
                )
            embed.assert_not_called()


if __name__ == "__main__":
    unittest.main()
