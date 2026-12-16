"""Base class for modular WinBar widgets and plugins."""

from __future__ import annotations

from typing import Any


class WinBarPlugin:
    """Base contract for built-in and user-authored WinBar plugins.

    Subclasses should define `id`, `name`, `description`, and `version`, and
    implement `get_state()` and optionally `handle_action(action, payload)`.
    """

    id: str = "unnamed"
    name: str = "Unnamed Plugin"
    description: str = ""
    version: str = "1.0.0"
    icon: str = "🧩"
    builtin: bool = False

    def __init__(self, enabled: bool = True) -> None:
        self.enabled: bool = enabled

    def get_state(self) -> dict[str, Any]:
        """Return a JSON-serializable state dictionary for the UI widget."""
        return {}

    def handle_action(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute a named plugin action and return a JSON-serializable result."""
        return {
            "ok": False,
            "message": f"Action '{action}' is not supported by plugin '{self.id}'.",
        }

    def to_dict(self, include_state: bool = True) -> dict[str, Any]:
        """Serialize plugin metadata and (when enabled) its current widget state."""
        data: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "icon": self.icon,
            "enabled": self.enabled,
            "builtin": self.builtin,
        }
        if include_state:
            if self.enabled:
                try:
                    data["state"] = self.get_state()
                except Exception as exc:
                    data["state"] = {"error": str(exc)}
            else:
                data["state"] = None
        return data
