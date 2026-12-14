# AHS-MediaDL 1.0.0 — Release checklist

This checklist separates automated checks from the final Fedora desktop checks.

## Automated checks

Run from the project root:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
python -m compileall -q src tests
bash -n scripts/install-user.sh scripts/uninstall-user.sh scripts/build-release.sh
bash scripts/build-release.sh
```

Verify generated checksums:

```bash
cd dist
sha256sum -c SHA256SUMS
```

## Fedora desktop smoke test

1. Confirm the system Python can import PyGObject, GTK 4, and libadwaita 1.
2. Install for the current user with `bash scripts/install-user.sh`.
3. Launch from the GNOME application grid and with `~/.local/bin/ahs-mediadl`.
4. Check the Arabic layout, right-side sidebar, page switching, window resizing, and application icon.
5. Add one URL and multiple URLs; verify scan, quick video, quick audio, subtitles, playlist contents, and Advanced options.
6. Download a video and an audio file; verify thumbnail/metadata embedding and that temporary thumbnail files are not left behind after successful embedding for supported containers.
7. Check pause, resume, cancel, retry, failed-task cleanup, and queue recovery after restarting the app.
8. Confirm completed items remain in the current Downloads page during the session and also appear once in History.
9. Restart the app: the Downloads page should start a fresh session, unfinished tasks should be restored, and completed entries should remain in History.
10. Check Settings, Tools, About, opening the downloads folder, and copying diagnostics.
11. Uninstall with `bash scripts/uninstall-user.sh`; verify the launcher, icon, and private app venv are removed while settings, history, downloads, and app-managed tools remain.

## Distribution note

The repository does not currently declare a source-code license. Choose and add an
appropriate license before publishing or redistributing the source as open source.
