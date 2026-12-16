# WinBar Plugin Authoring Guide

WinBar v0.3.0 features a zero-boilerplate modular plugin system. You can write a custom widget in **~20 lines of Python** and drop it into `~/.winbar/plugins/`.

---

## 1. Create Your Plugin in 20 Lines

Save a new file at `~/.winbar/plugins/hello_counter.py`:

```python
from winbar.plugins.base import WinBarPlugin


class HelloCounterPlugin(WinBarPlugin):
    id = "hello_counter"
    name = "Hello Counter"
    description = "Example custom widget that counts button clicks."
    version = "1.0.0"
    icon = "✨"

    def __init__(self) -> None:
        super().__init__(enabled=True)
        self.count = 0

    def get_state(self) -> dict:
        return {"clicks": self.count, "status": "Ready"}

    def handle_action(self, action: str, payload: dict | None = None) -> dict:
        if action == "increment":
            self.count += 1
            return {"ok": True, "message": f"Count is now {self.count}", "state": self.get_state()}
        return super().handle_action(action, payload)
```

Restart WinBar — `PluginManager` automatically discovers every `.py` file in `~/.winbar/plugins/` (files starting with `_` are ignored), persists its enabled/disabled state in `~/.winbar/plugins.json`, and renders it in the **Plugins & Widgets** tab.

---

## 2. Plugin Contract (`WinBarPlugin`)

| Attribute / Method | Type | Description |
| :--- | :--- | :--- |
| `id` | `str` | Unique slug identifier (e.g., `"my_widget"`). |
| `name` | `str` | Human-readable widget title shown in the UI. |
| `description` | `str` | One-line summary shown in the Plugins registry. |
| `version` | `str` | Semantic version string (e.g., `"1.0.0"`). |
| `icon` | `str` | Optional emoji/glyph displayed next to the title. |
| `enabled` | `bool` | Persisted automatically in `~/.winbar/plugins.json`. |
| `get_state()` | `() -> dict` | Returns a JSON-serializable dict representing live widget state. |
| `handle_action(action, payload)` | `(str, dict \| None) -> dict` | Handles interactive actions dispatched from the UI or REST API. |

> **Tip:** You can also expose a `create_plugin()` factory function or a module-level `PLUGIN = MyPlugin()` instance if your plugin needs custom initialization.

---

## 3. REST API Endpoints

Your plugin is immediately accessible over WinBar's local API (`127.0.0.1:41920`):

- **List all plugins + live state:** `GET /api/plugins`
- **Enable / disable a plugin:** `POST /api/plugins/{id}/toggle` with optional `{"enabled": true}`
- **Dispatch an action:** `POST /api/plugins/{id}/action` with `{"action": "increment", "payload": {}}`

---

## 4. Safety & Isolation

- Every plugin's `get_state()` and `handle_action()` calls are wrapped in error handlers so a bug in a custom plugin never crashes the WinBar tray or dashboard.
- Load errors are surfaced safely in `GET /api/plugins` under `load_errors`.
