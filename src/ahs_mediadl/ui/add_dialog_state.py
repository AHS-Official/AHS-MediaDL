"""Pure state helpers used by the add-download dialog."""
from __future__ import annotations
from .i18n import _

DOWNLOAD_MODE_SCAN = "scan"
DOWNLOAD_MODE_VIDEO = "video"
DOWNLOAD_MODE_AUDIO = "audio"


QUICK_VIDEO_QUALITY_VALUES = ("best", "worst", 144, 240, 360, 480, 720, 1080)
QUICK_AUDIO_QUALITY_VALUES = ("best", "worst")


def quick_quality_label(value: str | int) -> str:
    """Return the localized label for a quick-download quality choice."""
    if value == "best":
        return _('أفضل جودة')
    if value == "worst":
        return _('أسوأ جودة')
    return f"{int(value)}p"


_ACTION_LABELS = {
    DOWNLOAD_MODE_SCAN: _('فحص واختيار'),
    DOWNLOAD_MODE_VIDEO: _('تحميل فيديو سريع'),
    DOWNLOAD_MODE_AUDIO: _('تحميل صوت سريع'),
}


def action_label_for_download_mode(mode: str) -> str:
    """Return the primary action label for a selected download mode."""
    return _ACTION_LABELS.get(str(mode), _ACTION_LABELS[DOWNLOAD_MODE_SCAN])


def is_quick_download_mode(mode: str) -> bool:
    """Whether the selected mode bypasses the format-selection scan."""
    return mode in (DOWNLOAD_MODE_VIDEO, DOWNLOAD_MODE_AUDIO)


def quick_output_kind(mode: str) -> str | None:
    """Return the output kind for a quick mode, or None for scan-and-select."""
    if mode == DOWNLOAD_MODE_AUDIO:
        return "audio"
    if mode == DOWNLOAD_MODE_VIDEO:
        return "video"
    return None


def download_mode_from_switches(video_enabled: bool, audio_enabled: bool) -> str:
    """Resolve the two quick-download switches to one safe download mode."""
    if video_enabled and audio_enabled:
        # Conflicting choices fall back to scan; the UI normally prevents this state.
        return DOWNLOAD_MODE_SCAN
    if video_enabled:
        return DOWNLOAD_MODE_VIDEO
    if audio_enabled:
        return DOWNLOAD_MODE_AUDIO
    return DOWNLOAD_MODE_SCAN


def should_use_multi_url_scan(input_mode: str, url_count: int) -> bool:
    """Use the multi-result flow when multi-input is selected or many URLs exist."""
    try:
        count = max(0, int(url_count))
    except (TypeError, ValueError):
        count = 0
    return input_mode == "multi" or count > 1
