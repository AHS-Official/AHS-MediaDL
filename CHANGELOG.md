# Changelog

## 1.0.0 — First release

This release milestone completes the planned integration work across the existing
AHS-MediaDL project.

- Added functional per-download Advanced options for single and multiple URLs:
  thumbnail and metadata embedding, video remux container, subtitle format and
  embedding, and audio output format.
- Snapshotted Advanced options into each task so queued work keeps its original
  choices when global settings later change.
- Added Arabic right-alignment for interface labels while keeping URL input and
  the main header layout in their intended directions.
- Added a current-user Fedora installer and uninstaller, desktop launcher, and
  scalable application icon.
- Added a release build script that runs tests, syntax checks, installer checks,
  builds a wheel and source archive, and writes SHA-256 checksums.
- Removed `yt-dlp` from mandatory Python package dependencies. Tool installation
  remains an explicit user-approved action in Settings → Tools.
- Redesigned the Settings landing page with six clear, horizontal Adwaita-style section cards and a balanced wider window.
- Added concise page and group descriptions while preserving all existing settings, values, callbacks, and six categories.
- Added confirmation before restoring defaults and clarified that downloads and history are not deleted.
- Redesigned About with the installed application icon, app/version overview, runtime component versions, and a dedicated diagnostics-copy section.
- Redesigned the add-download dialog with grouped single/multiple URL selection and a three-way scan/video/audio mode selector.
- Replaced the oversized result thumbnail with a compact horizontal preview card and compact metadata rows; widened the add dialog to a balanced landscape layout.
- Separated current-session download items from the persistent completed-download archive. Completed downloads remain visible in the current session while being recorded once in history.
- Started a fresh downloads session on launch and restored only unfinished queue tasks; migrated legacy active history entries to interrupted session items.
- Recovered the add dialog after an empty quick-playlist scan and used libadwaita toast notifications for dialog feedback.
- Removed failed terminal tasks from the queue manager and cleaned only their tracked temporary files.
- Preserved unreadable or unsupported configuration/history files, blocked accidental overwrite, and reported save failures.
- Split the GTK presentation layer into focused modules while preserving existing workflows and keeping `legacy_app.py` as a compatibility facade.
- Removed stale rejected-patch files from the source tree.

## Main window navigation redesign (Stage 3)

- Replaced the single-page main layout with a right-side RTL navigation sidebar.
- Added separate Downloads and persistent History pages; current-session completed items remain in Downloads while also appearing in History.
- Moved archive management controls to the History page and scoped archive deletion to the persistent history only.
- Added compact list-row spacing, page-specific search results, and a wider default window.


## Stage 6 — UI code organization

- Split the add-download dialog into input, multi-URL, scan, and result workflow mixins.
- Split main-window behavior into downloads view, queue actions, tools, settings, and about mixins.
- Moved the GTK application lifecycle to `ui/downloader_app.py`.
- Reduced `legacy_app.py` to a backward-compatible import facade and updated the application entry point.
- Kept the existing GTK window as the single GObject-derived base for each composite window.
- No download, storage, preference, or visual behavior was intentionally changed.
