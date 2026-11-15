"""Minimal settings interface for components that only read configuration."""

from typing import Any, Protocol


class SettingsProvider(Protocol):
    """Read-only settings contract used by core and service components."""

    def get(self, key: str, default: Any = None) -> Any:
        """Return a setting value, falling back to ``default`` when absent."""
        ...
