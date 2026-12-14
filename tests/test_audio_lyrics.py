"""Tests for synced LRC lyrics embedding into MP3, M4A, and Opus audio files."""

from __future__ import annotations

import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mutagen.id3 import ID3
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus

from ahs_mediadl.config import AppSettings, ConfigManager
from ahs_mediadl.downloader import DownloadManager
from ahs_mediadl.history import HistoryStore
from ahs_mediadl.i18n import Translator, translate_postprocessor
from ahs_mediadl.lyrics import (
    find_companion_subtitles,
    parse_lrc_entries,
    process_audio_lyrics,
    srt_vtt_to_lrc,
)
from ahs_mediadl.models import DownloadItem, DownloadOptions, DownloadStatus, PresetType


def _make_sample_audio(path: Path, codec: str) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono",
            "-t",
            "0.2",
            "-c:a",
            codec,
            str(path),
        ],
        check=True,
        capture_output=True,
    )


class TestAudioLyrics(unittest.TestCase):
    def test_parse_lrc_and_srt_conversion(self) -> None:
        entries = parse_lrc_entries("[00:12.50][01:05.00] Chorus\n[00:02.10] Intro\n")
        self.assertEqual(entries, [("Intro", 2100), ("Chorus", 12500), ("Chorus", 65000)])

        srt = "1\n00:00:05,200 --> 00:00:08,000\n<i>Hello World</i>\n"
        self.assertEqual(srt_vtt_to_lrc(srt), "[00:05.20] Hello World")

    def test_find_companion_subtitles_with_brackets_in_title(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            audio = p / "Song [Official Video].mp3"
            audio.write_bytes(b"")
            sub_en = p / "Song [Official Video].en.lrc"
            sub_ar = p / "Song [Official Video].ar.lrc"
            other = p / "Song [Official Video] Remix.ar.lrc"
            for f in (sub_en, sub_ar, other):
                f.write_text("[00:01.00] line\n", encoding="utf-8")

            found = find_companion_subtitles(audio, preferred_langs=["ar", "en"])
            self.assertEqual(found, [sub_ar, sub_en])

    def test_embed_lyrics_mp3_m4a_opus_and_cleanup(self) -> None:
        lrc_body = "[00:00.10] السطر الأول\n[00:01.20] السطر الثاني\n"
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)

            mp3 = p / "track [1].mp3"
            _make_sample_audio(mp3, "libmp3lame")
            mp3_lrc = p / "track [1].ar.lrc"
            mp3_lrc.write_text(lrc_body, encoding="utf-8")
            self.assertTrue(process_audio_lyrics(mp3, preferred_langs=["ar"]))
            self.assertFalse(mp3_lrc.exists())
            id3 = ID3(str(mp3))
            self.assertIn("السطر الأول", id3.getall("USLT")[0].text)
            self.assertEqual(id3.getall("USLT")[0].lang, "ara")
            self.assertEqual(id3.getall("SYLT")[0].text, [("السطر الأول", 100), ("السطر الثاني", 1200)])

            m4a = p / "track2.m4a"
            _make_sample_audio(m4a, "aac")
            m4a_lrc = p / "track2.en.lrc"
            m4a_lrc.write_text(lrc_body, encoding="utf-8")
            self.assertTrue(process_audio_lyrics(m4a))
            self.assertFalse(m4a_lrc.exists())
            self.assertEqual(MP4(str(m4a))["\xa9lyr"], [lrc_body.strip()])

            opus = p / "track3.opus"
            _make_sample_audio(opus, "libopus")
            opus_lrc = p / "track3.ar.lrc"
            opus_lrc.write_text(lrc_body, encoding="utf-8")
            self.assertTrue(process_audio_lyrics(opus))
            self.assertFalse(opus_lrc.exists())
            self.assertEqual(OggOpus(str(opus))["LYRICS"], [lrc_body.strip()])

    def test_unsupported_audio_keeps_companion_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            wav = p / "sound.wav"
            wav.write_bytes(b"RIFF")
            lrc = p / "sound.ar.lrc"
            lrc.write_text("[00:01.00] text\n", encoding="utf-8")
            self.assertFalse(process_audio_lyrics(wav))
            self.assertTrue(lrc.exists())

    def test_downloader_embeds_lyrics_and_leaves_single_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            history = HistoryStore(tmp_path / "history.db")
            settings = AppSettings(download_dir=tmp, embed_audio_lyrics=True)
            seen_details: list[str] = []

            def on_updated(it: DownloadItem) -> None:
                if it.status == DownloadStatus.PROCESSING and it.status_detail:
                    seen_details.append(it.status_detail)

            manager = DownloadManager(lambda: settings, history, on_item_updated=on_updated)
            mp3_path = tmp_path / "My Song.mp3"
            lrc_path = tmp_path / "My Song.ar.lrc"
            _make_sample_audio(mp3_path, "libmp3lame")
            lrc_path.write_text("[00:00.50] كلمة\n", encoding="utf-8")

            item = DownloadItem(
                url="https://youtu.be/song",
                options=DownloadOptions(
                    preset=PresetType.AUDIO_MP3,
                    subtitles=True,
                    resolved_manual_subs=["ar"],
                    resolved_auto_subs=[],
                ),
            )
            with manager._lock:
                manager._items.append(item)
                manager._items_by_id[item.id] = item

            fake_stdout = io.StringIO(
                "\n".join(
                    [
                        "__PROGRESS__finished|1024|1024|NA|NA|NA",
                        f"__FILEPATH__{mp3_path}",
                    ]
                )
                + "\n"
            )

            class FakeProc:
                pid = 88888
                stdout = fake_stdout

                def wait(self) -> int:
                    return 0

            with mock.patch("ahs_mediadl.downloader.subprocess.Popen", return_value=FakeProc()):
                manager._run_download(item.id)

            self.assertEqual(item.status, DownloadStatus.COMPLETED)
            self.assertIn("EmbedLyrics", seen_details)
            self.assertEqual(
                translate_postprocessor("EmbedLyrics", Translator("ar")),
                "جاري تضمين الكلمات داخل الملف الصوتي...",
            )
            self.assertFalse(lrc_path.exists())
            self.assertTrue(mp3_path.exists())
            self.assertIn("كلمة", ID3(str(mp3_path)).getall("USLT")[0].text)

    def test_settings_default_and_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp) / "settings.json")
            self.assertTrue(cfg.settings.embed_audio_lyrics)
            cfg.settings.embed_audio_lyrics = False
            cfg.save()
            self.assertFalse(ConfigManager(Path(tmp) / "settings.json").settings.embed_audio_lyrics)


if __name__ == "__main__":
    unittest.main()
