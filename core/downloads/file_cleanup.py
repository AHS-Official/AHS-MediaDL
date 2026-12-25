"""Filesystem cleanup helpers for interrupted downloads."""

from __future__ import annotations

import os
import time

from utils.logger import logger


def cleanup_incomplete_download_files(save_path: str) -> None:
    """Remove an output file and its matching yt-dlp partial fragments.

    The retry delay gives Windows a short window to release files held by
    completed subprocesses. Files belonging to other downloads are untouched.
    """
    time.sleep(0.3)
    base_path = os.path.splitext(save_path)[0]
    folder, base_name = os.path.split(base_path)
    target_prefix = base_name + "."
    if not os.path.exists(folder):
        return

    try:
        for entry in os.listdir(folder):
            if entry == os.path.basename(save_path) or entry.startswith(target_prefix):
                path = os.path.join(folder, entry)
                if path.endswith((".part", ".ytdl")) or path == save_path:
                    # Retry removal up to 3 times to allow Windows locks to release.
                    for _ in range(3):
                        try:
                            if os.path.exists(path):
                                os.remove(path)
                            break
                        except OSError:
                            time.sleep(0.1)
    except Exception as error:
        logger.warning("Error during file cleanup for %s: %s", save_path, error)
