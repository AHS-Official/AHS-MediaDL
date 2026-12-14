"""Application entry point."""

from .ui.downloader_app import DownloaderApp


def main() -> int:
    """Run the AHS-MediaDL GTK application."""
    app = DownloaderApp()
    return app.run()
