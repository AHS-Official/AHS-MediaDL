"""Localized file-dialog filter helpers for media export."""

from utils.locales import tr

VIDEO_FORMATS = ("mp4", "mkv", "mov", "webm")


def build_media_save_filters(video_container: str, audio_container: str, is_audio: bool) -> str:
    """Build the save-file filter string for the selected media type."""
    if is_audio:
        return tr("audio_file_filter").format(extension=audio_container)

    filters = {
        extension: tr("video_file_filter").format(
            format=extension.upper(),
            extension=extension,
        )
        for extension in VIDEO_FORMATS
    }
    preferred_filter = filters.get(video_container, filters["mp4"])
    other_filters = [
        label for extension, label in filters.items()
        if extension != video_container
    ]
    return ";;".join((preferred_filter, *other_filters))
