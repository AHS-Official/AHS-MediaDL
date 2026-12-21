# AHS-MediaDL — Architecture Notes

> This document describes the implementation represented by the current source tree. It is not a promise that every boundary is already ideal or fully enforced.

## 1. Top-level layout

```text
AHS-MediaDL/
├── app/
├── core/
├── services/
├── managers/
├── gui/
├── utils/
├── assets/
├── tests/
├── docs/
├── main.py
├── pyproject.toml
└── requirements.txt
```

The project keeps eight main source/resource directories. `docs/` contains project documentation; `data/` and `logs/` are runtime-created directories and should not be treated as source packages.

## 2. Directory responsibilities

| Directory | Current responsibility | Main contents |
|---|---|---|
| `app/` | Application startup, Qt bootstrap, logging setup, and shared dependency construction | `bootstrap.py`, `application_services.py`, `logging_config.py` |
| `core/` | Download lifecycle primitives and media post-processing | `downloads/state.py`, `downloads/recovery.py`, `ffmpeg_handler.py` |
| `services/` | External process/service integration | `yt_dlp_service.py`, `binary_manager.py`, `platform_integration.py` |
| `managers/` | Long-lived application state and orchestration | download queue/manager, settings, history, network, notifications, theme |
| `gui/` | PySide6 presentation and Qt-bound workflow coordination | pages, components, dialogs, controllers, Qt workers, main window, icons |
| `utils/` | Reusable low-level helpers and protocols | paths, formatting, platform helpers, subtitles, theme data, locales, logging |
| `assets/` | Application and UI visual resources | application icon and SVG icons |
| `tests/` | Unit, integration, architecture-boundary, and structure tests | `test_*.py` |

### Important current implementation notes

- `gui/workers/download_worker.py` contains `DownloadWorker`, a `QThread` that currently coordinates the download lifecycle and calls the `yt-dlp` service and FFmpeg processing. It remains in `gui/workers/` because its lifecycle is tied to Qt. Moving Qt-independent execution logic into `core/` should be considered only as a separately tested refactor.
- `core/ffmpeg_handler.py` owns FFmpeg post-processing, including process cancellation and cleanup.
- `services/yt_dlp_service.py` wraps `yt-dlp` subprocess operations used by inspection workers and the retained legacy search page.
- `managers/download_manager.py` owns active/waiting worker tracking, scheduling integration, and network-pause coordination. The pure queue-selection policy is in `managers/download_queue.py`.
- `app/application_services.py` creates the long-lived managers and injects them into the main window.

## 3. Main execution paths

### Application startup

```text
main.py
  ├── configure logging
  ├── install the uncaught-exception hook
  └── app.bootstrap.run_main_app_mode()
        ├── create bootstrap settings/theme services
        ├── activate the saved language
        ├── initialize QApplication and single-instance IPC
        ├── create ApplicationServices
        └── construct gui.main_window.VideoDownloader
```

### Add-download inspection

```text
MainWindow add-download action
  └── AddDownloadDialog
        ├── AddDownloadInputPage
        └── SearchWorkflowController (inspection-only)
              └── InspectWorker
                    └── services.yt_dlp_service

InspectWorker result
  ├── FormatOptionsDialog
  └── PlaylistOptionsDialog
        └── DownloadController
```

The active add-download flow is owned by `AddDownloadDialog`; it no longer embeds or instantiates the legacy `SearchPage`. The workflow controller can run URL inspection without constructing a search-results controller. The old `SearchPage` and its YouTube search presentation remain in the source tree for now, but are not part of the main-window runtime path; removing that retained code is a separate cleanup after its remaining tests and compatibility surfaces are reviewed.

### Download and completion

```text
Media Panel / Search Result
  └── DownloadController
        ├── create DownloadCard and DownloadWorker
        └── enqueue worker in DownloadManager
              └── DownloadWorker (QThread)
                    ├── services.yt_dlp_service / yt-dlp process
                    └── core.ffmpeg_handler (when post-processing is needed)

DownloadCard completion signal
  └── DownloadController
        ├── save completion thumbnail
        ├── HistoryManager
        └── notification handling
```

The card is responsible for presenting progress and completion state. The controller coordinates completion side effects such as persisting the history record and notifying the user.

## 4. Compatibility exports

Two modules intentionally re-export implementations from more focused files:

- `gui/components/cards.py` re-exports `DownloadCard`, `HistoryCard`, and `SearchResultCard`.
- `gui/components/media_panels.py` re-exports `SingleVideoPanel`, `PlaylistPanel`, and `PLAYLIST_FORMATS`.

These are still imported by current application modules and tests. They are compatibility/export modules, not unused duplicate implementations. Do not remove them until their call sites have been migrated and compatibility requirements reviewed.

## 5. Runtime data and logs

- In source/development mode, `utils.paths.get_data_dir()` resolves to the project root. Managers create runtime files under `data/`, and logging creates `logs/app_errors.log`.
- In compiled mode on Windows, application data is stored under `%APPDATA%/AHS-MediaDL/`.
- In compiled mode on non-Windows platforms, application data is stored under `~/.local/share/AHS-MediaDL/`.
- `data/`, `logs/`, caches, and generated build artifacts are runtime/local content, not source files. `.gitignore` excludes them and development-tool caches.

## 6. Dependency and maintenance rules

1. Keep the eight main directories stable unless a real responsibility boundary requires a deliberate change.
2. Add subdirectories only when they group multiple cohesive modules; avoid creating folders for one-off files without a clear reason.
3. Keep Qt widgets and Qt lifecycle code under `gui/`.
4. Keep external-process and operating-system integration behind `services/` interfaces where practical.
5. Keep long-lived application state and coordination in `managers/` and `app/`, not in generic helpers.
6. Keep `utils/` independent of GUI widgets and application managers.
7. Preserve compatibility exports until all callers and tests have been migrated.
8. Treat file deletion as a separate verified change: search static and dynamic references, inspect runtime resource loading, and add regression coverage when appropriate.
9. Prefer responsibility and cohesion over reducing line count. Do not split or merge modules solely to change file size.

## 7. Development checks

```bash
python -m compileall -q .
python -m pytest -q
```

Optional development tools (`pytest`, `ruff`, and `mypy`) are listed in the `dev` extra in `pyproject.toml`.
