"""Crash-resistant JSON file writes using a same-directory temporary file."""

from __future__ import annotations

import json
import os
import tempfile
from typing import Any


def read_json(path: str, *, default: Any) -> Any:
    """Read UTF-8 JSON, returning ``default`` when the file does not exist."""
    try:
        with open(path, "r", encoding="utf-8") as stream:
            return json.load(stream)
    except FileNotFoundError:
        return default


def atomic_write_json(
    path: str,
    payload: Any,
    *,
    ensure_ascii: bool = True,
    indent: int | None = None,
) -> None:
    """Atomically replace *path* with JSON, leaving the old file on failure."""
    destination = os.path.abspath(os.path.expanduser(path))
    parent = os.path.dirname(destination) or "."
    os.makedirs(parent, exist_ok=True)

    fd, temporary_path = tempfile.mkstemp(
        prefix=f".{os.path.basename(destination)}.",
        suffix=".tmp",
        dir=parent,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=ensure_ascii, indent=indent)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(temporary_path, destination)
        temporary_path = ""

        # Persist the directory entry where the platform supports directory fsync.
        try:
            directory_fd = os.open(parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            # The file content has already been atomically replaced. Directory fsync
            # is an additional durability step and is not available on every FS.
            pass
    finally:
        if temporary_path and os.path.exists(temporary_path):
            try:
                os.unlink(temporary_path)
            except OSError:
                pass
