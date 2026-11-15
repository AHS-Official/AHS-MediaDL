"""Minimal settings interfaces used across application layers."""

from typing import Any, Protocol


class SettingsProvider(Protocol):
    """Read-only settings contract used by core and service components."""

    def get(self, key: str, default: Any = None) -> Any:
        """Return a setting value, falling back to ``default`` when absent."""
        ...


class MutableSettingsProvider(SettingsProvider, Protocol):
    """Settings contract for components that also persist configuration."""

    def set(
        self, key: str, value: Any, save_immediately: bool = True
    ) -> None:
        """Update a setting and optionally persist it immediately."""
        ...

    def save(self) -> bool:
        """Persist pending settings and report whether the write succeeded."""
        ...
