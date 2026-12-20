"""Qt workers that run yt-dlp operations outside the GUI thread."""

import urllib.parse
import urllib.request
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThread, Signal

from services.yt_dlp_service import run_ytdlp_json, run_ytdlp_json_stream
from utils.formatting import format_bytes, get_video_resolution_label
from utils.locales import tr
from utils.logger import logger
from utils.settings_protocol import SettingsProvider


class ThumbnailRunnableSignals(QObject):
    thumb_loaded = Signal(int, bytes)
    thumb_finished = Signal(int)


class ThumbnailRunnable(QRunnable):
    def __init__(self, index, thumbnail_url):
        super().__init__()
        self.setAutoDelete(False)
        self.index = index
        self.thumbnail_url = thumbnail_url
        self.signals = ThumbnailRunnableSignals()

    def run(self):
        try:
            if not self.thumbnail_url:
                return
            url = self.thumbnail_url
            if url.startswith("//"):
                url = f"https:{url}"
            elif not url.startswith("http"):
                url = f"https://img.youtube.com/vi/{self.thumbnail_url}/hqdefault.jpg"
            headers = {"User-Agent": "Mozilla/5.0"}
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as response:
                data = response.read()
                self.signals.thumb_loaded.emit(self.index, data)
        except Exception as e:
            logger.warning(f"Thumbnail error for {self.thumbnail_url}: {e}")
        finally:
            self.signals.thumb_finished.emit(self.index)


class SearchWorker(QThread):
    results_signal = Signal(list)
    error_signal = Signal(str)

    def __init__(self, query, video_offset=1, playlist_offset=1, *, settings: SettingsProvider):
        super().__init__()
        self.settings = settings
        self.query = query
        self.video_offset = video_offset
        self.playlist_offset = playlist_offset
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        if self._is_cancelled:
            return
        try:
            # 1. Fetch videos
            video_query = f"ytsearch500:{self.query}"
            v_items = f"{self.video_offset}:{self.video_offset + 9}"
            v_args = ["--flat-playlist", "--playlist-items", v_items, video_query]
            info = run_ytdlp_json(
                v_args, cancel_check=lambda: self._is_cancelled, settings=self.settings
            )
            if self._is_cancelled:
                return
            videos = []
            for entry in info.get("entries", []):
                if entry:
                    title = entry.get("title", "")
                    bad_titles = ["[private video]", "[deleted video]", "[unavailable video]"]
                    if not title or title.lower() in bad_titles:
                        continue
                    is_live = entry.get("is_live") is True
                    live_status = str(entry.get("live_status", "")).lower()
                    dur = entry.get("duration")
                    if (
                        is_live
                        or live_status in ("is_live", "is_upcoming")
                        or dur is None
                        or dur <= 0
                    ):
                        continue
                    thumb = entry.get("thumbnail")
                    if not thumb and entry.get("thumbnails"):
                        thumb = entry.get("thumbnails")[0].get("url")
                    videos.append(
                        {
                            "id": entry.get("id"),
                            "title": title,
                            "url": entry.get("url")
                            or f"https://www.youtube.com/watch?v={entry.get('id')}",
                            "thumbnail": thumb,
                            "uploader": entry.get("uploader")
                            or entry.get("channel", "Unknown Channel"),
                            "duration": entry.get("duration"),
                            "view_count": entry.get("view_count"),
                            "is_playlist": False,
                        }
                    )

            if self._is_cancelled:
                return

            # 2. Fetch playlists
            encoded_query = urllib.parse.quote_plus(self.query)
            playlist_query = (
                f"https://www.youtube.com/results?search_query={encoded_query}&sp=EgIQAw%253D%253D"
            )
            p_items = f"{self.playlist_offset}:{self.playlist_offset + 4}"
            p_args = ["--flat-playlist", "--playlist-items", p_items, playlist_query]
            info_p = run_ytdlp_json(
                p_args, cancel_check=lambda: self._is_cancelled, settings=self.settings
            )
            if self._is_cancelled:
                return
            playlists = []
            for entry in info_p.get("entries", []):
                if entry:
                    title = entry.get("title", "")
                    if not title:
                        continue
                    thumb = entry.get("thumbnail")
                    if not thumb and entry.get("thumbnails"):
                        thumb = entry.get("thumbnails")[0].get("url")
                    playlists.append(
                        {
                            "id": entry.get("id"),
                            "title": title,
                            "url": entry.get("url")
                            or f"https://www.youtube.com/playlist?list={entry.get('id')}",
                            "thumbnail": thumb,
                            "uploader": entry.get("uploader")
                            or entry.get("channel", "Unknown Channel"),
                            "duration": None,
                            "view_count": entry.get("video_count") or entry.get("playlist_count"),
                            "is_playlist": True,
                        }
                    )

            # 3. Interleave and merge results (e.g. 2 videos, 1 playlist)
            merged = []
            v_idx = 0
            p_idx = 0
            while v_idx < len(videos) or p_idx < len(playlists):
                for _ in range(2):
                    if v_idx < len(videos):
                        merged.append(videos[v_idx])
                        v_idx += 1
                if p_idx < len(playlists):
                    merged.append(playlists[p_idx])
                    p_idx += 1

            if self._is_cancelled:
                return
            self.results_signal.emit(merged)
        except Exception as e:
            if not self._is_cancelled:
                self.error_signal.emit(str(e))


class SingleInspectRunnable(QRunnable):
    def __init__(
        self,
        index,
        url,
        callback,
        cancel_check: Callable[[], bool] | None = None,
        *,
        settings: SettingsProvider,
    ):
        super().__init__()
        self.settings = settings
        self.index = index
        self.url = url
        self.callback = callback
        self.cancel_check = cancel_check

    def _is_cancelled(self) -> bool:
        return bool(self.cancel_check and self.cancel_check())

    def run(self):
        if self._is_cancelled():
            return

        clean_url = self.url.strip()
        if clean_url.lower().startswith("dl:"):
            clean_url = clean_url[3:].strip()
        try:
            info = run_ytdlp_json(
                ["--flat-playlist", clean_url],
                cancel_check=self.cancel_check,
                settings=self.settings,
            )
            if self._is_cancelled():
                return

            video_title = info.get("title", clean_url)
            video_id = info.get("id")
            duration = info.get("duration")
            self.callback(self.index, video_id, video_title, clean_url, duration)
        except Exception as e:
            # Cancellation is expected during batch inspection. Do not report it
            # as a failed URL or invoke a callback after the parent was cancelled.
            if self._is_cancelled():
                return
            logger.warning(f"Error inspecting url {clean_url}: {e}")
            self.callback(self.index, None, clean_url, clean_url, None)


class InspectWorker(QThread):
    result_signal = Signal(str, int, bytes, list, dict, dict)
    playlist_signal = Signal(str, bytes, list)
    thumbnail_signal = Signal(bytes)
    error_signal = Signal(str)

    def __init__(self, url, *, settings: SettingsProvider):
        super().__init__()
        self.settings = settings
        self.url = url
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    @staticmethod
    def format_size(bytes_size):
        if not bytes_size:
            return "(Size Unknown)"
        return format_bytes(bytes_size)

    @staticmethod
    def get_video_label(h):
        return get_video_resolution_label(h)

    def calc_audio_size(self, bitrate_kbps, duration_sec):
        if not duration_sec:
            return "(Size Unknown)"
        mb = (bitrate_kbps * duration_sec) / 8000
        return f"{mb:.1f} MB"

    @staticmethod
    def normalize_format_options(formats):
        """Return the individual downloadable A/V streams for advanced selection."""
        normalized = []
        for item in formats or []:
            if not isinstance(item, dict):
                continue
            format_id = item.get("format_id")
            if format_id is None:
                continue
            vcodec = item.get("vcodec") or "none"
            acodec = item.get("acodec") or "none"
            has_video = vcodec != "none"
            has_audio = acodec != "none"
            if not has_video and not has_audio:
                continue
            normalized.append(
                {
                    "format_id": str(format_id),
                    "ext": str(item.get("ext") or ""),
                    "resolution": str(item.get("resolution") or ""),
                    "width": item.get("width"),
                    "height": item.get("height"),
                    "fps": item.get("fps"),
                    "vcodec": str(vcodec),
                    "acodec": str(acodec),
                    "abr": item.get("abr"),
                    "tbr": item.get("tbr"),
                    "filesize": item.get("filesize") or item.get("filesize_approx"),
                    "format_note": str(item.get("format_note") or ""),
                    "format": str(item.get("format") or ""),
                    "has_video": has_video,
                    "has_audio": has_audio,
                }
            )
        return normalized

    def run(self):
        if self._is_cancelled:
            return

        show_thumbnails = self.settings.get("show_thumbnails", True)

        if isinstance(self.url, list):
            from services.multi_url_service import MultiURLScanService, parse_multi_urls

            title = tr("packages_title")
            urls = parse_multi_urls(self.url)
            if not urls:
                self.playlist_signal.emit(title, b"", [])
                return

            try:
                results = MultiURLScanService(self.settings).scan_many(
                    urls,
                    cancel_check=lambda: self._is_cancelled,
                )
            except Exception as error:
                if not self._is_cancelled:
                    self.error_signal.emit(str(error))
                return

            if self._is_cancelled:
                return

            entries = []
            for result in results:
                if self._is_cancelled:
                    return
                info = dict(result.info or {})
                format_options = self.normalize_format_options(info.get("formats") or [])
                has_video = any(item.get("has_video") for item in format_options)
                has_audio = any(item.get("has_audio") for item in format_options)
                thumbnail = info.get("thumbnail")
                if not thumbnail and info.get("thumbnails"):
                    last_thumbnail = info["thumbnails"][-1]
                    if isinstance(last_thumbnail, dict):
                        thumbnail = last_thumbnail.get("url")

                scan_success = bool(result.success and (has_video or has_audio))
                scan_error = result.error
                if result.success and not scan_success:
                    scan_error = tr("multi_url_no_formats")

                entries.append(
                    {
                        "id": info.get("id"),
                        "title": str(info.get("title") or result.url),
                        "url": str(info.get("webpage_url") or result.url),
                        "original_index": result.index + 1,
                        "thumbnail": thumbnail,
                        "duration": info.get("duration"),
                        "view_count": info.get("view_count"),
                        "upload_date": info.get("upload_date") or info.get("release_date"),
                        "uploader": info.get("uploader") or info.get("channel") or "",
                        "platform_key": result.platform_key,
                        "platform_name": result.platform_name,
                        "format_options": format_options,
                        "info": info,
                        "multi_url_item": True,
                        "scan_success": scan_success,
                        "scan_error": scan_error,
                    }
                )

            if not self._is_cancelled:
                self.playlist_signal.emit(title, b"", entries)
            return

        limit = self.settings.get("mix_playlist_limit", 50)
        is_auto_playlist = False
        if isinstance(self.url, str):
            url_upper = self.url.upper()
            if (
                "LIST=RD" in url_upper
                or "LIST=UL" in url_upper
                or "LIST=LL" in url_upper
                or "LIST=LM" in url_upper
                or "LIST=WL" in url_upper
            ):
                is_auto_playlist = True

        extra_args = ["--flat-playlist", "--lazy-playlist"]
        if is_auto_playlist and limit > 0:
            extra_args += ["--playlist-end", str(limit)]
        extra_args.append(self.url)

        if self._is_cancelled:
            return

        subtitles_dict = {}
        try:
            stream_state = {
                "first_info": None,
                "is_playlist": False,
                "title": None,
                "playlist_id": None,
                "uploader": "",
                "thumbnail_url": None,
                "entries": [],
            }
            bad_titles = {"[private video]", "[deleted video]", "[unavailable video]"}

            def update_playlist_metadata(item):
                if not stream_state["title"]:
                    stream_state["title"] = (
                        item.get("playlist_title")
                        or item.get("playlist")
                        or item.get("playlist_id")
                    )
                if not stream_state["playlist_id"]:
                    stream_state["playlist_id"] = item.get("playlist_id")
                if not stream_state["uploader"]:
                    stream_state["uploader"] = (
                        item.get("playlist_uploader")
                        or item.get("playlist_channel")
                        or item.get("uploader")
                        or item.get("channel")
                        or ""
                    )
                if not stream_state["thumbnail_url"]:
                    # Flat per-video JSON does not guarantee a playlist cover.
                    # Prefer it when supplied, otherwise use the first video thumb.
                    stream_state["thumbnail_url"] = item.get("playlist_thumbnail") or item.get(
                        "thumbnail"
                    )

            def append_playlist_entry(item):
                video_title = item.get("title") or ""
                if not isinstance(video_title, str) or not video_title:
                    return
                if video_title.lower() in bad_titles:
                    return
                if item.get("is_live") is True or str(item.get("live_status", "")).lower() in (
                    "is_live",
                    "is_upcoming",
                ):
                    return

                stream_state["entries"].append(
                    {
                        "id": item.get("id"),
                        "title": video_title,
                        "url": item.get("url")
                        or f"https://www.youtube.com/watch?v={item.get('id')}",
                        "original_index": item.get("playlist_index")
                        or item.get("playlist_autonumber")
                        or len(stream_state["entries"]) + 1,
                        "thumbnail": item.get("thumbnail"),
                        "duration": item.get("duration"),
                        "view_count": item.get("view_count"),
                        "upload_date": item.get("upload_date") or item.get("release_date"),
                        "uploader": item.get("uploader")
                        or item.get("channel")
                        or stream_state["uploader"],
                    }
                )

            def looks_like_playlist_entry(item):
                return bool(
                    item.get("playlist_title")
                    or item.get("playlist")
                    or item.get("playlist_id")
                    or item.get("playlist_index") is not None
                )

            def collect_json_item(item):
                if stream_state["is_playlist"]:
                    update_playlist_metadata(item)
                    append_playlist_entry(item)
                    return

                first_info = stream_state["first_info"]
                if first_info is None:
                    if looks_like_playlist_entry(item):
                        stream_state["is_playlist"] = True
                        update_playlist_metadata(item)
                        append_playlist_entry(item)
                    else:
                        # Keep only one full record until we know whether this
                        # URL resolves to a single video or a multi-entry list.
                        stream_state["first_info"] = item
                    return

                # A second JSON record means yt-dlp resolved a playlist even if
                # this extractor omitted the optional playlist context fields.
                stream_state["is_playlist"] = True
                stream_state["first_info"] = None
                update_playlist_metadata(first_info)
                append_playlist_entry(first_info)
                update_playlist_metadata(item)
                append_playlist_entry(item)

            run_ytdlp_json_stream(
                extra_args,
                collect_json_item,
                cancel_check=lambda: self._is_cancelled,
                settings=self.settings,
            )
            if self._is_cancelled:
                return

            def emit_playlist(title, thumbnail_url, entries):
                self.playlist_signal.emit(title, b"", entries)
                if thumbnail_url and show_thumbnails and not self._is_cancelled:
                    try:
                        req = urllib.request.Request(
                            thumbnail_url,
                            headers={"User-Agent": "Mozilla/5.0"},
                        )
                        image_data = urllib.request.urlopen(req, timeout=5).read()
                        if image_data:
                            self.thumbnail_signal.emit(image_data)
                    except Exception as err:
                        logger.error(f"Failed to download playlist thumbnail: {err}")

            if stream_state["is_playlist"]:
                title = stream_state["title"] or stream_state["playlist_id"] or "Unknown Playlist"
                emit_playlist(title, stream_state["thumbnail_url"], stream_state["entries"])
                return

            info = stream_state["first_info"]
            if info is None:
                # Empty playlists produce no --dump-json records. Preserve the
                # previous empty-playlist behavior with a small single-JSON fallback.
                info = run_ytdlp_json(
                    extra_args,
                    cancel_check=lambda: self._is_cancelled,
                    settings=self.settings,
                )
                if self._is_cancelled:
                    return
                if "entries" in info:
                    title = info.get("title", "Unknown Playlist")
                    playlist_uploader = info.get("uploader") or info.get("channel") or ""
                    entries = []
                    for entry_index, entry in enumerate(info.get("entries", []), start=1):
                        if not entry:
                            continue
                        video_title = entry.get("title", "")
                        if not isinstance(video_title, str) or not video_title:
                            continue
                        if video_title.lower() in bad_titles:
                            continue
                        if entry.get("is_live") is True or str(
                            entry.get("live_status", "")
                        ).lower() in ("is_live", "is_upcoming"):
                            continue
                        entries.append(
                            {
                                "id": entry.get("id"),
                                "title": video_title,
                                "url": entry.get("url")
                                or f"https://www.youtube.com/watch?v={entry.get('id')}",
                                "original_index": entry.get("playlist_index") or entry_index,
                                "thumbnail": entry.get("thumbnail"),
                                "duration": entry.get("duration"),
                                "view_count": entry.get("view_count"),
                                "upload_date": entry.get("upload_date")
                                or entry.get("release_date"),
                                "uploader": entry.get("uploader")
                                or entry.get("channel")
                                or playlist_uploader,
                            }
                        )
                    emit_playlist(title, info.get("thumbnail"), entries)
                    return

            if info.get("is_live") or str(info.get("live_status", "")).lower() in (
                "is_live",
                "is_upcoming",
            ):
                raise Exception(tr("err_live_stream_not_supported"))

            thumbnail_url = info.get("thumbnail")
            title = info.get("title", "Unknown Title")
            duration = info.get("duration", 0)
            formats = info.get("formats", [])
            video_formats = {}
            for f in formats:
                size = f.get("filesize") or f.get("filesize_approx") or 0
                h = f.get("height")
                if f.get("vcodec") != "none" and h and h >= 144:
                    if h not in video_formats or size > video_formats[h]:
                        video_formats[h] = size
            format_list = []
            for h in sorted(video_formats.keys(), reverse=True):
                size_str = self.format_size(video_formats[h])
                label = self.get_video_label(h)
                display_text = f"{h}p - {label} - {size_str}"
                format_code = f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best"
                format_list.append(
                    {"type": "video", "label": display_text, "format_code": format_code}
                )
            if video_formats:
                format_list.append({"type": "separator"})

            audio_formats = {}
            for f in formats:
                if f.get("vcodec") == "none" and f.get("acodec") != "none":
                    abr = f.get("abr") or 0
                    ext = f.get("ext") or ""
                    abr_int = int(round(abr)) if abr > 0 else 0
                    if abr_int > 0:
                        key = (ext, abr_int)
                        size = f.get("filesize") or f.get("filesize_approx") or 0
                        if key not in audio_formats or size > audio_formats[key]["size"]:
                            audio_formats[key] = {
                                "format_id": f.get("format_id"),
                                "ext": ext,
                                "abr": abr_int,
                                "size": size,
                            }
            sorted_audio = sorted(audio_formats.values(), key=lambda x: x["abr"], reverse=True)
            for f_info in sorted_audio:
                abr = f_info["abr"]
                ext = f_info["ext"].upper()
                size_str = self.format_size(f_info["size"])
                display_text = f"{ext} ({abr}kbps) - {size_str}"
                format_code = f"audio:{f_info['format_id']}:{f_info['ext']}:{abr}"
                format_list.append(
                    {"type": "audio", "label": display_text, "format_code": format_code}
                )

            subs = info.get("subtitles")
            if isinstance(subs, dict):
                for lang in subs.keys():
                    subtitles_dict[lang] = {"type": "Manual", "code": lang}
            auto_subs = info.get("automatic_captions")
            if isinstance(auto_subs, dict):
                for lang in auto_subs.keys():
                    if lang not in subtitles_dict:
                        subtitles_dict[lang] = {"type": "Auto", "code": lang}

            extra_info = {
                "uploader": info.get("uploader") or info.get("channel") or "",
                "view_count": info.get("view_count"),
                "upload_date": info.get("upload_date") or info.get("release_date") or "",
                "thumbnail_url": thumbnail_url,
                "format_options": self.normalize_format_options(formats),
            }
            self.result_signal.emit(title, duration, b"", format_list, subtitles_dict, extra_info)
            if thumbnail_url and show_thumbnails and not self._is_cancelled:
                try:
                    req = urllib.request.Request(
                        thumbnail_url, headers={"User-Agent": "Mozilla/5.0"}
                    )
                    image_data = urllib.request.urlopen(req, timeout=5).read()
                    if image_data:
                        self.thumbnail_signal.emit(image_data)
                except Exception as e:
                    logger.error(f"Failed to download video thumbnail: {e}")
        except Exception as e:
            if self._is_cancelled:
                return
            import traceback

            traceback.print_exc()
            self.error_signal.emit(tr("status_error_prefix") + str(e))
