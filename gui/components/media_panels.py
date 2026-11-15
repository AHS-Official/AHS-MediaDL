"""Compatibility exports for media preview panels.

Implementations live in dedicated modules so each panel can be maintained
independently without changing existing import paths.
"""

from gui.components.single_video_panel import SingleVideoPanel
from gui.components.playlist_panel import PLAYLIST_FORMATS, PlaylistPanel

__all__ = ["SingleVideoPanel", "PlaylistPanel", "PLAYLIST_FORMATS"]
