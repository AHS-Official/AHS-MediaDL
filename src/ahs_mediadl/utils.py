"""Small, side-effect-free formatting and yt-dlp metadata helpers."""
from .ui.i18n import _, get_language

from datetime import datetime
import time


def human_size(b):
    if not b:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if b < 1024:
            return f"{b:.1f} {unit}"
        b /= 1024
    return f"{b:.1f} TB"


def human_time_ago(ts):
    if not ts:
        return ""
    delta = time.time() - ts
    if delta < 60:
        return _('الآن')
    if delta < 3600:
        amount = int(delta // 60)
        unit = _('دقيقة' if amount == 1 else 'دقائق')
    elif delta < 86400:
        amount = int(delta // 3600)
        unit = _('ساعة' if amount == 1 else 'ساعات')
    elif delta < 604800:
        amount = int(delta // 86400)
        unit = _('يوم' if amount == 1 else 'أيام')
    else:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")

    if get_language() == "en":
        return f"{amount} {unit} ago"
    return f"منذ {amount} {unit}"


def format_views(n):
    if not n:
        return "—"
    if n >= 1_000_000_000:
        return f"{n/1_000_000_000:.1f}B"
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)


def build_format_list(info, *, prefer_mp4=False):
    """Build one video choice per resolution, optionally preferring MP4.

    The selector only changes the preferred native source format. It never
    re-encodes video merely to satisfy the MP4 preference.
    """
    videos, audios = {}, []
    for f in info.get("formats", []):
        vcodec = f.get("vcodec", "none")
        acodec = f.get("acodec", "none")
        height = f.get("height")
        ext = (f.get("ext") or "").lower()
        size = f.get("filesize") or f.get("filesize_approx")

        if vcodec != "none" and acodec != "none" and height:
            progressive = True
        elif vcodec != "none" and acodec == "none" and height:
            progressive = False
        else:
            progressive = None

        if progressive is not None:
            current = {
                "format_id": f["format_id"],
                "height": height,
                "progressive": progressive,
                "ext": ext,
                "label": (
                    f"{height}p • {ext.upper()} • ~{human_size(size)}"
                    if progressive else
                    f"{height}{_('p + صوت • ')}{ext.upper()} • ~{human_size(size)}"
                ),
                "tbr": float(f.get("tbr") or f.get("vbr") or 0),
            }
            old = videos.get(height)
            rank = (
                0 if prefer_mp4 and ext == "mp4" else 1,
                0 if progressive else 1,
                -current["tbr"],
                str(current["format_id"]),
            )
            if old is None:
                videos[height] = current
            else:
                old_rank = (
                    0 if prefer_mp4 and old.get("ext") == "mp4" else 1,
                    0 if old.get("progressive") else 1,
                    -float(old.get("tbr") or 0),
                    str(old.get("format_id", "")),
                )
                if rank < old_rank:
                    videos[height] = current
        elif vcodec == "none" and acodec != "none" and f.get("abr"):
            audios.append({
                "format_id": f["format_id"], "abr": f.get("abr"),
                "ext": ext,
                "label": f"{int(f['abr'])}kbps • {ext.upper()} • ~{human_size(size)}",
            })

    video_list = sorted(videos.values(), key=lambda x: -x["height"])
    audio_list = sorted(audios, key=lambda x: -(x["abr"] or 0))[:3]
    return video_list + audio_list


def lang_display_name(code):
    is_auto = "(auto)" in code
    base = code.replace(" (auto)", "")
    short = base.split("-")[0].split("_")[0]
    mapping = {
        "ar": _('العربية'), "en": _('الإنجليزية'), "fr": _('الفرنسية'),
        "es": _('الإسبانية'), "de": _('الألمانية'), "it": _('الإيطالية'),
        "ru": _('الروسية'), "ja": _('اليابانية'), "ko": _('الكورية'),
        "zh": _('الصينية'), "tr": _('التركية'), "hi": _('الهندية'),
        "pt": _('البرتغالية'), "fa": _('الفارسية'), "ur": _('الأردية'),
        "id": _('الإندونيسية'), "nl": _('الهولندية'), "pl": _('البولندية'),
        "th": _('التايلاندية'), "vi": _('الفيتنامية'), "he": _('العبرية'),
        "sv": _('السويدية'), "uk": _('الأوكرانية'), "ro": _('الرومانية'),
        "cs": _('التشيكية'), "el": _('اليونانية'), "da": _('الدنماركية'),
        "fi": _('الفنلندية'), "no": _('النرويجية'), "hu": _('الهنغارية'),
        "bg": _('البلغارية'), "sr": _('الصربية'), "hr": _('الكرواتية'),
        "sk": _('السلوفاكية'), "ta": _('التاميلية'), "ml": _('المالايالامية'),
        "bn": _('البنغالية'), "fil": _('الفلبينية'), "my": _('البورمية'),
        "km": _('الخميرية'), "lo": _('اللاوية'), "ne": _('النيبالية'),
        "si": _('السنهالية'), "sw": _('السواحيلية'), "am": _('الأمهرية'),
    }
    name = mapping.get(short, base)
    if is_auto:
        return f"{name}{_(' (تلقائي)')}"
    return name
