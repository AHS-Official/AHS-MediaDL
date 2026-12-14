"""Safe destination preparation, filename helpers, and partial cleanup."""

from __future__ import annotations

import os
from pathlib import Path
import re
import threading
from typing import Any

from ..core.models import DownloadTask
from .errors import OutputDirectoryError


_INVALID_FILENAME = re.compile(r"[\\/:*?%\"<>|\x00-\x1f]")
_SPACE_RUN = re.compile(r"\s+")


class FileService:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._tracked_paths: dict[str, set[Path]] = {}
        self._initial_files: dict[str, set[Path]] = {}
        self._output_templates: dict[str, str] = {}

    @staticmethod
    def sanitize_stem(value: str, *, fallback: str = "download") -> str:
        stem = _INVALID_FILENAME.sub("_", str(value or ""))
        stem = _SPACE_RUN.sub(" ", stem).strip(" .")
        if not stem or stem in {".", ".."}:
            stem = fallback
        # Avoid hidden dotfiles and pathological path lengths.
        return stem[:180].rstrip(" .") or fallback

    @staticmethod
    def prepare_directory(directory: str | os.PathLike[str]) -> Path:
        raw = str(directory or "").strip()
        if not raw:
            raise OutputDirectoryError("No download directory was selected.")
        path = Path(raw).expanduser()
        try:
            path.mkdir(parents=True, exist_ok=True)
            resolved = path.resolve(strict=True)
            if not resolved.is_dir() or not os.access(resolved, os.W_OK | os.X_OK):
                raise OSError("Directory is not writable")
            return resolved
        except OSError as exc:
            raise OutputDirectoryError(f"Cannot use download directory {path}: {exc}") from exc

    def build_output_template(self, task: DownloadTask) -> str:
        with self._lock:
            existing_template = self._output_templates.get(task.id)
        directory = self.prepare_directory(task.download_dir)
        if not existing_template:
            existing_template = task.extra_data.get("output_template")
        if existing_template:
            candidate = Path(str(existing_template)).expanduser()
            try:
                candidate_parent = candidate.parent.resolve(strict=True)
            except OSError as exc:
                raise OutputDirectoryError(
                    f"Cannot validate the saved output path for task {task.id}: {exc}"
                ) from exc
            if (
                candidate_parent != directory
                or not candidate.name
                or "%(ext)s" not in candidate.name
            ):
                raise OutputDirectoryError(
                    f"Saved output path for task {task.id} is outside its download directory."
                )
            result = str(directory / candidate.name)
            with self._lock:
                self._output_templates[task.id] = result
            task.extra_data["output_template"] = result
            return result

        # A single-item scan may provide an output filename without changing
        # the media title stored in the queue/history metadata.  The value is
        # still reduced to a safe stem and collision-checked in the selected
        # destination directory.
        requested_filename = task.extra_data.get("output_filename")
        title = str(
            requested_filename if requested_filename is not None else task.title
        ).strip()
        if not title:
            title = task.title.strip()
        if title:
            stem = self.sanitize_stem(title)
            with self._lock:
                reserved = {
                    Path(template).name.replace(".%(ext)s", "")
                    for other_id, template in self._output_templates.items()
                    if other_id != task.id
                }
            stem = self.unique_stem(directory, stem, reserved_stems=reserved)
            filename_template = f"{stem}.%(ext)s"
        else:
            filename_template = "%(title)s.%(ext)s"
        result = str(directory / filename_template)
        with self._lock:
            # Preserve a task's output name across pause/resume and retry.
            result = self._output_templates.setdefault(task.id, result)
        task.extra_data["output_template"] = result
        return result

    @staticmethod
    def unique_stem(
        directory: Path,
        stem: str,
        *,
        reserved_stems: set[str] | None = None,
    ) -> str:
        # Directories also occupy names in the filesystem and must not be
        # selected as an output filename stem.
        existing = {entry.name for entry in directory.iterdir()}
        reserved = reserved_stems or set()

        def is_taken(candidate: str) -> bool:
            return (
                any(name == candidate or name.startswith(f"{candidate}.") for name in existing)
                or any(name == candidate or name.startswith(f"{candidate}.") for name in reserved)
            )

        if not is_taken(stem):
            return stem
        index = 1
        while is_taken(f"{stem} ({index})"):
            index += 1
        return f"{stem} ({index})"

    def begin_task(self, task: DownloadTask) -> None:
        """Snapshot existing files so cancellation never deletes prior user data."""
        root = self.prepare_directory(task.download_dir)
        try:
            initial = {entry.resolve() for entry in root.iterdir() if entry.is_file()}
        except OSError:
            initial = set()
        with self._lock:
            # Keep the original pre-task snapshot across retries/resumes. A
            # file created by an earlier attempt must not become "preexisting".
            self._initial_files.setdefault(task.id, initial)

    def track_paths(self, task_id: str, *paths: str | os.PathLike[str] | None,
                    allowed_directory: str | os.PathLike[str]) -> None:
        root = Path(allowed_directory).expanduser().resolve()
        with self._lock:
            initial = set(self._initial_files.get(task_id, set()))
        accepted: set[Path] = set()
        for raw in paths:
            if not raw:
                continue
            candidate = Path(raw).expanduser()
            try:
                resolved = candidate.resolve(strict=False)
                if os.path.commonpath((str(root), str(resolved))) != str(root):
                    continue
                # Existing final outputs are user data and must never be
                # removed by a later cancellation. Existing .part files are
                # different: they belong to the resumable task being retried.
                is_resume_fragment = resolved.name.endswith((".part", ".ytdl"))
                if resolved not in initial or is_resume_fragment:
                    accepted.add(resolved)
            except (OSError, ValueError):
                continue
        if accepted:
            with self._lock:
                self._tracked_paths.setdefault(task_id, set()).update(accepted)

    def tracked_paths(self, task_id: str) -> tuple[Path, ...]:
        with self._lock:
            return tuple(sorted(self._tracked_paths.get(task_id, set())))


    def normalize_single_subtitle_filename(
        self, task: DownloadTask, media_filepath: str, language: str
    ) -> str | None:
        """Drop the language suffix for a single newly-created subtitle sidecar.

        Multiple languages keep yt-dlp's language suffixes. Existing user files
        are never renamed, and an existing target path is never overwritten.
        """
        if not media_filepath or not language:
            return None
        media = Path(media_filepath).expanduser()
        try:
            root = Path(task.download_dir).expanduser().resolve(strict=True)
            media_parent = media.parent.resolve(strict=True)
            if media_parent != root or not media.is_file():
                return None
        except OSError:
            return None

        with self._lock:
            initial = set(self._initial_files.get(task.id, set()))

        prefix = f"{media.stem}."
        requested = str(language).lower().replace("_", "-").split("-")[0]
        try:
            candidates = tuple(root.iterdir())
        except OSError:
            return None

        for candidate in candidates:
            if not candidate.is_file() or not candidate.name.startswith(prefix):
                continue
            try:
                resolved = candidate.resolve(strict=True)
            except OSError:
                continue
            if resolved in initial:
                continue
            suffix = candidate.suffix
            language_token = candidate.name[len(prefix):-len(suffix)] if suffix else ""
            actual = language_token.lower().replace("_", "-").split("-")[0]
            if not actual or actual != requested:
                continue
            target = media.with_suffix(suffix)
            if target.exists():
                return None
            try:
                candidate.rename(target)
            except OSError:
                return None
            with self._lock:
                tracked = self._tracked_paths.setdefault(task.id, set())
                tracked.discard(resolved)
                tracked.add(target.resolve(strict=False))
            return str(target)
        return None

    def forget_task(self, task_id: str) -> None:
        with self._lock:
            self._tracked_paths.pop(task_id, None)
            self._initial_files.pop(task_id, None)
            self._output_templates.pop(task_id, None)

    def cleanup_partial_files(self, task: DownloadTask) -> tuple[str, ...]:
        """Delete only paths observed from this task, after its worker has stopped."""
        with self._lock:
            paths = self._tracked_paths.pop(task.id, set())
            initial_files = self._initial_files.pop(task.id, set())
            self._output_templates.pop(task.id, None)
        removed: list[str] = []
        candidates: set[Path] = set()
        for path in paths:
            candidates.add(path)
            candidates.add(Path(f"{path}.part"))
            candidates.add(Path(f"{path}.ytdl"))
            if path.name.endswith(".part"):
                candidates.add(path.with_name(path.name[:-5]))
        root_value = str(Path(task.download_dir).expanduser().resolve())
        for candidate in candidates:
            try:
                resolved = candidate.resolve(strict=False)
                if os.path.commonpath((root_value, str(resolved))) != root_value:
                    continue
                if resolved in initial_files and not resolved.name.endswith((".part", ".ytdl")):
                    continue
                if resolved.is_file():
                    resolved.unlink()
                    removed.append(str(resolved))
            except (OSError, ValueError):
                continue
        return tuple(removed)

    @staticmethod
    def resolve_final_filepath(info: dict[str, Any], ydl: Any) -> str:
        filepath = info.get("filepath")
        if filepath:
            return str(filepath)
        for requested in info.get("requested_downloads") or []:
            if requested.get("filepath"):
                return str(requested["filepath"])
        try:
            return str(ydl.prepare_filename(info))
        except Exception:
            return ""
