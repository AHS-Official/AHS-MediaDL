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
