<p align="center">
  <img src="assets/logo.jpg" width="84" alt="WinBar Logo" />
</p>

![WinBar Hero](assets/hero.jpg)

# WinBar

**Ultra-Light Liquid Glass Windows Tray Super-Toolkit (v0.3.0)**

[![Version 0.3.0](https://img.shields.io/badge/Version-0.3.0-5ce1ff?style=for-the-badge)](#feature-matrix)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Platform: Windows 11/10 + Cross-Platform](https://img.shields.io/badge/Windows-10%20%2F%2011%20%7C%20Cross--Platform-0078D6?style=for-the-badge&logo=windows11&logoColor=white)](https://www.microsoft.com/windows)
[![UI: Liquid Glass](https://img.shields.io/badge/UI-Liquid%20Glass%20Mica-5ce1ff?style=for-the-badge)](#architecture)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Zero Electron](https://img.shields.io/badge/Electron-0%20MB%20Bloat-34d399?style=for-the-badge)](#feature-matrix)
[![License: MIT](https://img.shields.io/badge/License-MIT-a78bfa?style=for-the-badge)](LICENSE)

WinBar brings the crisp utility of macOS menu-bar power tools to Windows — combining a **native Windows system tray controller**, a **translucent Apple Liquid Glass / Windows 11 Mica dashboard** served locally on `127.0.0.1`, a **modular Python plugin architecture**, and a **Voice-to-Action command bar**. No Electron, no background telemetry bloat, instant startup.

---

## Feature Matrix

| Module | What It Does | Implementation | Status |
| :--- | :--- | :--- | :---: |
| **Live System Mini-Monitor** | Real-time CPU %, RAM used/total, Disk %, Battery & AC status, live Network ↓/↑ speeds + SVG sparklines | `psutil` stateful sampler | ✅ Phase 1 |
| **WSL2 & Standby RAM Reclaimer** | Detects `vmmem` / `vmmemWSL` usage & active distros; 1-click working-set trim or safe confirmed `wsl --shutdown` | `psutil` + Win32 `EmptyWorkingSet` + `wsl.exe` | ✅ Phase 1 |
| **Dev Port Killer** | Scans live listening TCP ports, highlights dev ports (`3000`, `5173`, `8000`, `8080`, `5432`, etc.), 1-click process termination with self/system guards | `psutil.net_connections(kind="inet")` | ✅ Phase 1 |
| **Focus / Battery Mode Toggle** | 1-click switch between High Performance & Power Saver, persisting previous plan GUID for clean restore | Native `powercfg` + JSON state | ✅ Phase 1 |
| **Native Windows Tray + CLI** | Glossy Liquid Glass tray orb with quick actions, plus `--web-only` and `--status` CLI modes | `pystray` + `Pillow` + `uvicorn` | ✅ Phase 1 |
| **Smart Clipboard History** | Deduplicated local SQLite clipboard history (`~/.winbar/clipboard.db`), background Win32 poller, instant search, pin/unpin, 1-click copy & clear unpinned | `sqlite3` + Win32 `ctypes` (`CF_UNICODETEXT`) | ✅ Phase 2 |
| **Instant Screenshot OCR** | 1-click Full Screen or Active Window capture with Windows native WinRT OCR (zero model downloads) & automatic copy to clipboard | `Pillow.ImageGrab` + `Windows.Media.Ocr.OcrEngine` | ✅ Phase 2 |
| **Caffeine / Keep-Awake Mode** | Prevents sleep & display dimming with timer presets (`15m`, `30m`, `1h`, `∞`), live countdown, and automatic expiry | Win32 `SetThreadExecutionState` | ✅ Phase 2 |
| **Auto-Unplug Battery Rules** | Background AC watcher that switches to Power Saver when unplugged and restores your previous scheme when plugged back in | `psutil.sensors_battery()` + `powercfg` | ✅ Phase 2 |
| **Modular Widget & Plugin Architecture** | Built-in **Pomodoro Focus Timer**, **Local Ollama AI Manager**, and **Quick Scratchpad Notes**, plus auto-discovery of custom `~/.winbar/plugins/*.py` widgets ([Plugin Guide](PLUGIN_GUIDE.md)) | `WinBarPlugin` + `PluginManager` | ✅ Phase 3 |
| **Voice-to-Action Command Engine** | Glowing command bar with Web Speech API mic + text fallback for natural commands (*"kill port 3000"*, *"focus mode on"*, *"caffeine 30 minutes"*, *"start pomodoro"*, *"status"*) | `voice.py` + Web Speech API | ✅ Phase 3 |
| **Cross-Platform Graceful Support** | Safe non-Windows fallbacks across telemetry, ports, power, caffeine, and clipboard modules without `ctypes.windll` or `powercfg` crashes | OS-guarded adapters | ✅ Phase 3 |
| **Liquid Glass UI v3** | Translucent 4-tab HUD (**Overview**, **Clipboard History**, **Quick Tools**, **Plugins & Widgets**) + glowing Voice/Command Bar | `backdrop-filter: blur(24px)` | ✅ Phase 3 |

---

## Architecture

```mermaid
flowchart LR
    Tray["Native Windows Tray\n(pystray + Pillow)"] -->|Opens / Quick Actions| UI["Liquid Glass UI v3\n(Voice Bar · Overview · Clipboard · Tools · Plugins)"]
    CLI["CLI Entrypoint\n(winbar / --web-only / --status)"] --> API["Local FastAPI Server\n(127.0.0.1:41920)"]
    UI -->|Live JSON Poll & REST| API

    subgraph Core["WinBar Core Modules (Zero Electron)"]
        API --> MON["monitor.py\nCPU · RAM · Disk · Batt · Net"]
        API --> WSL["wsl.py\nvmmem · Win32 Trim · wsl --shutdown"]
        API --> PORTS["ports.py\nTCP Port Scanner · Safe PID Killer"]
        API --> PWR["power.py\npowercfg · Auto-Unplug Watcher"]
        API --> CLIP["clipboard.py\nSQLite History · Win32 Poller"]
        API --> OCR["ocr.py\nImageGrab · Windows WinRT OCR"]
        API --> CAFF["caffeine.py\nSetThreadExecutionState · Timer"]
        API --> VOICE["voice.py\nNatural-Language Voice-to-Action"]
        API --> PLUG["plugins/\nPomodoro · Ollama · Notes · ~/.winbar/plugins"]
    end
```

---

## Modular Plugins & Custom Widgets

WinBar v0.3.0 ships with **3 built-in modular widgets** out of the box:

1. **🍅 Pomodoro Focus Timer** — 25m focus / 5m break timer with live countdown, progress bar, start/pause/reset, and session counter.
2. **🦙 Local Ollama AI Manager** — Queries `http://127.0.0.1:11434/api/tags` & `/api/ps` with a short timeout to display installed & actively loaded local LLM models (with graceful offline status when Ollama isn't running).
3. **📝 Quick Scratchpad Notes** — Instant local checklist persisted in `~/.winbar/notes.json` (add, check off, delete, clear done).

Want to build your own widget in 20 lines of Python? Read the **[Plugin Authoring Guide (PLUGIN_GUIDE.md)](PLUGIN_GUIDE.md)**.

---

## Voice-to-Action Commands

Click the glowing **🎙️ Mic button** (Web Speech API) or type directly into the top Command Bar:

- `"kill port 3000"` / `"stop port 5173"`
- `"focus mode on"` / `"battery mode"` / `"normal mode"`
- `"reclaim ram"` / `"free memory"`
- `"caffeine 30 minutes"` / `"keep awake"` / `"caffeine off"`
- `"start pomodoro"` / `"pause pomodoro"` / `"reset pomodoro"`
- `"screenshot ocr"` / `"capture text"`
- `"status"` / `"how is my cpu"`

---

## Quick Start (1-Command Install & Run)

<details>
<summary><strong>🐣 New to GitHub / Python? Simple 3-Step Beginner Guide</strong></summary>

Never used GitHub or Python before? No problem — WinBar runs **100% locally on your own PC**, sends zero data to the internet, and nothing in it can break Windows.

1. **Install Python (one-time setup):**
   - Go to [python.org/downloads](https://www.python.org/downloads/) and click the big yellow **Download Python** button.
   - Run the installer and make sure to check **"Add python.exe to PATH"** at the bottom before clicking **Install Now**.
2. **Download WinBar:**
   - At the top of this GitHub page, click the green **`<> Code`** button, then click **Download ZIP**.
   - Right-click the downloaded `winbar-main.zip` file and choose **Extract All…** to unzip it into a normal folder (for example, on your Desktop).
3. **Start WinBar:**
   - Open the unzipped `winbar` folder, right-click inside an empty space, and choose **Open in Terminal** (or **Open PowerShell window here**).
   - Type these two lines one at a time and press **Enter** after each:
     ```powershell
     pip install -e .
     winbar
     ```
   - Your browser will automatically open the glowing **WinBar Liquid Glass Dashboard** with a built-in **Welcome Quick Guide** explaining every button in plain English!

</details>

### Option A: Run with `uv` (Recommended)

```powershell
# Clone and run immediately in an isolated uv environment
git clone https://github.com/your-org/winbar.git
cd winbar
uv run winbar
```

Or install as a global CLI tool with `uv`:

```powershell
uv tool install .
winbar
```

### Option B: Run with `pip`

```powershell
pip install -e .
winbar
```

### CLI Modes

| Command | Behavior |
| :--- | :--- |
| `winbar` | Launches the native Windows system tray icon + starts the local server (`127.0.0.1:41920`) + opens the Liquid Glass UI. |
| `winbar --web-only` | Starts only the local Liquid Glass web dashboard without a tray icon. |
| `winbar --no-open` | Starts WinBar silently without auto-opening a browser tab. |
| `winbar --status` | Prints a crisp one-shot telemetry summary (CPU, RAM, Disk, Battery, Network, WSL2, Power Plan, Caffeine, Clipboard, Plugins, Dev Ports) and exits with code `0`. |
| `python -m winbar --status` | Module-mode equivalent of `winbar --status`. |

---

## Roadmap

### Phase 1 — Core MVP (Complete — v0.1.0)
- [x] Native Windows system tray icon (`pystray` + `Pillow`)
- [x] Translucent Liquid Glass local dashboard (`127.0.0.1`, zero Electron)
- [x] Live CPU, RAM, Disk, Battery, and Network speed mini-monitor with sparklines
- [x] WSL2 `vmmem` detector, Win32 working-set RAM trimmer, and confirmed `wsl --shutdown`
- [x] Dev Port Killer with common dev port tagging and protected PID guards
- [x] Focus / Battery Mode toggle via `powercfg` with clean previous-plan restore
- [x] CLI `--status` & `--web-only` modes + automated `pytest` suite

### Phase 2 — Productivity & Power Tools (Complete — v0.2.0)
- [x] Smart Clipboard History (`~/.winbar/clipboard.db`) with zero-dep Win32 polling, search, pin/unpin, copy & clear unpinned
- [x] Instant Screenshot OCR via `Pillow.ImageGrab` + Windows native `Windows.Media.Ocr.OcrEngine` (auto-copies to clipboard)
- [x] Caffeine / Keep-Awake Mode (`SetThreadExecutionState`) with `15m / 30m / 1h / ∞` presets and automatic expiry timer
- [x] Auto-Unplug Battery Rules watcher (auto Power Saver on battery, automatic scheme restore on AC reconnect)
- [x] Liquid Glass UI v2 with sleek translucent tabs (**Overview**, **Clipboard History**, **Quick Tools**)

### Phase 3 — Modular Plugins, Voice-to-Action & Cross-Platform (Complete — v0.3.0)
- [x] Modular Widget & Plugin Architecture (`WinBarPlugin`, `PluginManager`, auto-discovery from `~/.winbar/plugins/`, persisted `~/.winbar/plugins.json`)
- [x] 3 built-in widgets: **Pomodoro Focus Timer**, **Local Ollama AI Manager**, and **Quick Scratchpad Notes** (`~/.winbar/notes.json`)
- [x] Voice-to-Action Command Engine (`voice.py` + `/api/voice/command` + glowing Web Speech API & text fallback Command Bar)
- [x] Cross-platform graceful degradation for Linux/macOS without `ctypes.windll` or `powercfg` crashes
- [x] Liquid Glass UI v3 **Plugins & Widgets** tab + [PLUGIN_GUIDE.md](PLUGIN_GUIDE.md) + full automated `pytest` coverage

---

## Development & Testing

```powershell
uv venv
uv pip install -e ".[dev]"
uv run pytest -v
uv run python -m winbar --status
```

---

## License

Released under the [MIT License](LICENSE).
