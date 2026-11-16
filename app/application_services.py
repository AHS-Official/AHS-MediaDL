"""Composition root for application-wide managers and services.

Create shared application dependencies in one place, then pass the resulting
container to the main window and its controllers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from managers.download_manager import DownloadManager
    from managers.history_manager import HistoryManager
    from managers.network_manager import NetworkManager, NetworkTracker
    from managers.notification_manager import NotificationManager
    from managers.settings_manager import SettingsManager
    from managers.theme_manager import ThemeManager


@dataclass(slots=True)
class ApplicationServices:
    """Shared application dependencies with an explicit owner and lifetime."""

    settings_manager: SettingsManager
    theme_manager: ThemeManager
    network_manager: NetworkManager
    network_tracker: NetworkTracker
    history_manager: HistoryManager
    notification_manager: NotificationManager
    download_manager: DownloadManager

    def attach_to(self, parent) -> None:
        """Tie Qt-based service lifetimes to the main application window."""
        for service in (
            self.settings_manager,
            self.network_manager,
            self.network_tracker,
            self.download_manager,
        ):
            set_parent = getattr(service, "setParent", None)
            if callable(set_parent) and service.parent() is None:
                set_parent(parent)


def create_bootstrap_services() -> tuple[SettingsManager, ThemeManager]:
    """Create the settings and theme dependencies needed before Qt setup."""
    from managers.settings_manager import SettingsManager
    from managers.theme_manager import ThemeManager

    settings_manager = SettingsManager()
    return settings_manager, ThemeManager(settings_manager)


def create_application_services(
    settings_manager: SettingsManager,
    theme_manager: ThemeManager | None = None,
) -> ApplicationServices:
    """Create the application's shared managers after QApplication exists."""
    if settings_manager is None:
        raise ValueError("Application services require a settings manager")

    from gui.workers.download_worker import DownloadWorker
    from managers.download_manager import DownloadManager
    from managers.history_manager import HistoryManager
    from managers.network_manager import NetworkManager, NetworkTracker
    from managers.notification_manager import NotificationManager
    from managers.theme_manager import ThemeManager as RuntimeThemeManager

    resolved_theme_manager = theme_manager or RuntimeThemeManager(settings_manager)
    network_manager = NetworkManager()
    network_tracker = NetworkTracker(settings_manager)
    history_manager = HistoryManager()
    notification_manager = NotificationManager(settings_manager)
    download_manager = DownloadManager(
        settings_manager,
        network_manager,
        worker_factory=DownloadWorker,
    )

    return ApplicationServices(
        settings_manager=settings_manager,
        theme_manager=resolved_theme_manager,
        network_manager=network_manager,
        network_tracker=network_tracker,
        history_manager=history_manager,
        notification_manager=notification_manager,
        download_manager=download_manager,
    )
