"""Build yt-dlp media format selectors from quick quality choices."""


def build_video_format_selector(
    *, max_height: int | None = None, worst: bool = False
) -> str:
    """Return a yt-dlp selector for the requested video quality."""
    if worst:
        return "worstvideo+worstaudio/worst"
    if max_height is None or max_height <= 0:
        return "bestvideo+bestaudio/best"
    return (
        f"bestvideo[height<={max_height}]+bestaudio/"
        f"best[height<={max_height}]/best"
    )


def build_audio_format_selector(*, worst: bool = False) -> str:
    """Return the quick audio-only yt-dlp selector."""
    audio_format = "worstaudio" if worst else "bestaudio"
    return f"audio:{audio_format}:m4a:128"


def build_quick_format_selector(mode: str, quality=None) -> str:
    """Build the format selector for a quick video or audio quality choice."""
    if mode == "audio":
        return build_audio_format_selector(worst=quality == "worst")

    if quality == "worst":
        return build_video_format_selector(worst=True)
    max_height = quality if isinstance(quality, int) else None
    return build_video_format_selector(max_height=max_height)


def resolve_quick_video_format_id(format_options, quality) -> str:
    """Choose the inspected video-only format matching a quick quality choice."""
    if quality in ("best", None):
        return "bestvideo"

    heights = []
    for item in format_options or ():
        if (
            not isinstance(item, dict)
            or not item.get("has_video")
            or item.get("has_audio")
            or not item.get("format_id")
        ):
            continue
        try:
            height = int(item.get("height") or 0)
        except (TypeError, ValueError):
            continue
        if height:
            heights.append((height, str(item["format_id"])))

    if quality == "worst":
        return min(heights, default=(0, ""))[1]

    if isinstance(quality, int):
        eligible = [item for item in heights if item[0] <= quality]
        if eligible:
            return max(eligible)[1]
        if heights:
            return min(heights)[1]

    return "bestvideo"


def resolve_quick_audio_format_id(format_options, quality) -> str:
    """Choose the inspected audio-only format matching a quick quality choice."""
    if quality == "best":
        return "bestaudio"

    bitrates = []
    for item in format_options or ():
        if (
            not isinstance(item, dict)
            or not item.get("has_audio")
            or item.get("has_video")
            or not item.get("format_id")
        ):
            continue
        try:
            bitrate = float(item.get("abr") or item.get("tbr") or 0)
        except (TypeError, ValueError):
            continue
        if bitrate:
            bitrates.append((bitrate, str(item["format_id"])))

    if not bitrates:
        return ""
    selected = min(bitrates) if quality == "worst" else max(bitrates)
    return selected[1]
