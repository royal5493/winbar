"""Plugin manager: loads built-in widgets, discovers ~/.winbar/plugins/*.py, persists config."""

from __future__ import annotations

import importlib.util
import inspect
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from winbar.plugins.base import WinBarPlugin
from winbar.plugins.builtins import OllamaPlugin, PomodoroPlugin, QuickNotesPlugin


class PluginManager:
    """Manages WinBar built-in and dynamically discovered user plugins."""

    def __init__(
        self,
        plugins_dir: Path | None = None,
        config_file: Path | None = None,
        notes_file: Path | None = None,
        load_builtins: bool = True,
    ) -> None:
        base_dir = Path.home() / ".winbar"
        self.plugins_dir = plugins_dir or (base_dir / "plugins")
        self.config_file = config_file or (base_dir / "plugins.json")
        self.notes_file = notes_file or (base_dir / "notes.json")
        self._lock = threading.Lock()
        self._enabled_map: dict[str, bool] = self._load_config()
        self._plugins: dict[str, WinBarPlugin] = {}
        self._load_errors: list[dict[str, str]] = []

        if load_builtins:
            self._register_builtins()
        self.discover_user_plugins()

    def _load_config(self) -> dict[str, bool]:
        try:
            if self.config_file.exists():
                raw = json.loads(self.config_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    enabled_section = raw.get("enabled", raw)
                    if isinstance(enabled_section, dict):
                        return {str(k): bool(v) for k, v in enabled_section.items()}
        except Exception:
            pass
        return {}

    def _save_config(self) -> None:
        tmp_path: Path | None = None
        try:
            self.config_file.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps({"enabled": dict(self._enabled_map)}, indent=2)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(self.config_file.parent),
                prefix=".plugins_",
                suffix=".tmp",
                delete=False,
            ) as tf:
                tf.write(data)
                tmp_path = Path(tf.name)
            os.replace(tmp_path, self.config_file)
        except Exception:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def register(self, plugin: WinBarPlugin) -> None:
        """Register a plugin instance and apply persisted enabled state."""
        with self._lock:
            if plugin.id in self._enabled_map:
                plugin.enabled = self._enabled_map[plugin.id]
            else:
                self._enabled_map[plugin.id] = bool(plugin.enabled)
            self._plugins[plugin.id] = plugin

    def _register_builtins(self) -> None:
        for plugin in (
            PomodoroPlugin(),
            OllamaPlugin(),
            QuickNotesPlugin(notes_file=self.notes_file),
        ):
            self.register(plugin)

    def discover_user_plugins(self) -> list[str]:
        """Dynamically import user-authored `.py` plugins from `~/.winbar/plugins/`."""
        loaded_ids: list[str] = []
        if not self.plugins_dir.exists() or not self.plugins_dir.is_dir():
            return loaded_ids

        for py_file in sorted(self.plugins_dir.glob("*.py")):
            if py_file.name.startswith("_"):
                continue
            try:
                module_name = f"winbar_user_plugin_{py_file.stem}"
                spec = importlib.util.spec_from_file_location(module_name, py_file)
                if spec is None or spec.loader is None:
                    continue
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)

                instances: list[WinBarPlugin] = []

                # Support factory `create_plugin()`, module-level `PLUGIN`, or WinBarPlugin subclasses
                factory = getattr(module, "create_plugin", None)
                if callable(factory):
                    created = factory()
                    if isinstance(created, WinBarPlugin):
                        instances.append(created)
                elif isinstance(getattr(module, "PLUGIN", None), WinBarPlugin):
                    instances.append(getattr(module, "PLUGIN"))
                else:
                    for _, obj in inspect.getmembers(module, inspect.isclass):
                        if (
                            issubclass(obj, WinBarPlugin)
                            and obj is not WinBarPlugin
                            and obj.__module__ == module_name
                        ):
                            instances.append(obj())

                for inst in instances:
                    inst.builtin = False
                    self.register(inst)
                    loaded_ids.append(inst.id)
            except Exception as exc:
                self._load_errors.append({"file": str(py_file.name), "error": str(exc)})

        return loaded_ids

    def get_plugin(self, plugin_id: str) -> WinBarPlugin | None:
        with self._lock:
            return self._plugins.get(plugin_id)

    def list_plugins(self, include_state: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            plugins = list(self._plugins.values())
        return [p.to_dict(include_state=include_state) for p in plugins]

    def toggle_plugin(self, plugin_id: str, enabled: bool | None = None) -> dict[str, Any]:
        with self._lock:
            plugin = self._plugins.get(plugin_id)
            if plugin is None:
                return {"ok": False, "message": f"Plugin '{plugin_id}' not found."}
            new_enabled = (not plugin.enabled) if enabled is None else bool(enabled)
            plugin.enabled = new_enabled
            self._enabled_map[plugin_id] = new_enabled
            self._save_config()

        return {
            "ok": True,
            "plugin": plugin.to_dict(include_state=True),
            "message": f"{plugin.name} {'enabled' if new_enabled else 'disabled'}.",
        }

    def dispatch_action(
        self,
        plugin_id: str,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        plugin = self.get_plugin(plugin_id)
        if plugin is None:
            return {"ok": False, "message": f"Plugin '{plugin_id}' not found."}
        if not plugin.enabled:
            return {"ok": False, "message": f"Plugin '{plugin.name}' is currently disabled."}
        try:
            result = plugin.handle_action(action, payload or {})
            if not isinstance(result, dict):
                return {"ok": True, "result": result, "state": plugin.get_state()}
            return result
        except Exception as exc:
            return {"ok": False, "message": f"Plugin '{plugin.name}' action failed: {exc}"}

    def get_summary(self) -> dict[str, Any]:
        with self._lock:
            plugins = list(self._plugins.values())
            errors = list(self._load_errors)
        enabled_count = sum(1 for p in plugins if p.enabled)
        return {
            "total": len(plugins),
            "enabled": enabled_count,
            "user_count": sum(1 for p in plugins if not p.builtin),
            "plugins_dir": str(self.plugins_dir),
            "load_errors": errors,
        }
