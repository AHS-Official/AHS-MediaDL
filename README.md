# AHS-MediaDL

AHS-MediaDL is a GTK 4 / libadwaita desktop application for managing media
downloads from websites supported by `yt-dlp`. It provides a multi-task queue,
pause/resume/cancel controls, queue recovery, playlist handling, smart subtitle
selection, multiple-URL scanning, and an application-managed tools workflow.

## Features

- Single URL, playlist, quick download, and multiple-URL workflows.
- Queue-based downloads with concurrent workers, progress events, retry handling,
  pause/resume/cancel, and recovery after an application restart.
- Playlist and YouTube Mix handling, including the configured Mix-only item cap.
- Smart playlist subtitles with manual-caption priority and original-language
  automatic captions; translated automatic captions are not selected.
- Multiple-URL result scanning, platform grouping, selection, and per-video quality.
- A Tools Manager for detecting system and app-managed `yt-dlp` / FFmpeg copies.
- Download preferences saved into each queued task so later setting changes do
  not silently alter tasks that are already waiting.

## Fedora runtime requirements

The desktop UI requires Python 3, GTK 4, libadwaita 1, and PyGObject. On Fedora,
install the desktop bindings from the distribution repositories before using the
user installer:

```bash
sudo dnf install python3 python3-gobject gtk4 libadwaita
```

FFmpeg/FFprobe, `yt-dlp`, and a supported JavaScript runtime are managed separately.
The application does not install or update those tools silently. Open **Settings →
Tools** to inspect the detected versions and approve an app-managed installation
or update. System tools remain owned by Fedora's package manager. You can also
install them yourself through your preferred trusted package source.

For current YouTube support, `yt-dlp` may require its matching `yt-dlp-ejs` package
and a supported JavaScript runtime. The Tools page reports the detected EJS and
runtime status. The app does not silently install Deno, Node.js, or QuickJS.

## Install for the current user

From the extracted project directory:

```bash
bash scripts/install-user.sh
```

The installer:

- creates a private Python environment under
  `~/.local/share/ahs-mediadl/venv`;
- exposes Fedora's GTK/PyGObject bindings to that environment;
- installs the AHS-MediaDL Python package without installing `yt-dlp` as an
  implicit dependency;
- adds a desktop launcher and application icon for the current user;
- does not use `sudo` and does not modify system Python packages.

The app can then be launched from the desktop application menu or with:

```bash
~/.local/bin/ahs-mediadl
```

The application-managed media tools use the separate directory
`~/.local/share/ahs-mediadl/bin` and `~/.local/share/ahs-mediadl/python-packages`.

## Uninstall

From the project directory:

```bash
bash scripts/uninstall-user.sh
```

This removes the user launcher, icon, and private Python environment. It preserves
application settings, history, queue recovery data, downloads, and app-managed
media tools. Remove those data locations manually only when you explicitly want
to delete them.

## Development

Create a virtual environment that can see the system-installed GTK bindings:

```bash
python3 -m venv --system-site-packages .venv
. .venv/bin/activate
python -m pip install --no-deps -e .
```

The `system-ytdlp` optional extra is available for developers who explicitly want
`yt-dlp` installed into their current Python environment:

```bash
python -m pip install -e '.[system-ytdlp]'
```

For normal app use, prefer the Tools Manager so the selected tool source and
Python API stay in sync.

Run tests and syntax checks:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
python -m compileall -q src tests
```

Before publishing, follow the Fedora desktop smoke-test checklist in
`docs/RELEASE-CHECKLIST.md`. Headless unit tests and package builds do not replace
running the GTK interface on a Fedora desktop.

Build release artifacts (wheel, source archive, and SHA-256 checksums):

```bash
bash scripts/build-release.sh
```

Output is written to `dist/`. The build script runs the unit tests, syntax checks,
installer-shell syntax checks, and a wheel import check before creating artifacts.

## User data locations

- Configuration: `~/.config/ahs-mediadl/config.json`
- Download history: `~/.config/ahs-mediadl/history.json`
- Queue recovery: `~/.config/ahs-mediadl/queue.json`
- App-managed tools: `~/.local/share/ahs-mediadl/bin/`
- App-managed Python tool packages: `~/.local/share/ahs-mediadl/python-packages/`
- Default download folder: `~/Downloads/AHS-MediaDL/`

## Compatibility and release notes

- Python 3.10 or newer.
- GTK 4 and libadwaita 1 are required for the desktop UI.
- Site support depends on the installed and selected `yt-dlp` release.
- Browser login/cookies are outside the currently implemented scope.
- Live website extraction and the GTK desktop session should be smoke-tested on
a Fedora desktop before publishing each release.

No project source-code license was present in the supplied repository. A license
must be selected and added before redistributing this project as open source.


## Internal UI structure

The GTK presentation layer is split by responsibility under `src/ahs_mediadl/ui/`:

- `main_window.py` composes the main GTK window from focused behavior mixins.
- `downloads_view.py` owns filtering, history presentation, rows, and thumbnails.
- `queue_actions.py` owns queue, download, and history actions.
- `tools_view.py`, `settings_view.py`, and `about_view.py` own their respective screens and actions.
- `add_dialog.py` composes the add-download dialog from input, multi-URL, scan, and results mixins.
- `downloader_app.py` owns the GTK application lifecycle.
- `legacy_app.py` remains as a compatibility facade for existing imports.

This organization changes code ownership and module boundaries only; the existing workflows and GTK widgets remain the same.
