![WinBar Hero](assets/hero.jpg)

# WinBar

**Ultra-Light Liquid Glass Windows Tray Super-Toolkit**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Platform: Windows 11/10](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6?style=for-the-badge&logo=windows11&logoColor=white)](https://www.microsoft.com/windows)
[![UI: Liquid Glass](https://img.shields.io/badge/UI-Liquid%20Glass%20Mica-5ce1ff?style=for-the-badge)](#architecture)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Zero Electron](https://img.shields.io/badge/Electron-0%20MB%20Bloat-34d399?style=for-the-badge)](#feature-matrix)
[![License: MIT](https://img.shields.io/badge/License-MIT-a78bfa?style=for-the-badge)](LICENSE)

WinBar brings the crisp utility of macOS menu-bar power tools to Windows — combining a **native Windows system tray controller** with a **translucent Apple Liquid Glass / Windows 11 Mica dashboard** served locally on `127.0.0.1`. No Electron, no background telemetry bloat, instant startup.

---

## Feature Matrix

| Module | What It Does | Implementation | Status |
| :--- | :--- | :--- | :---: |
| **Live System Mini-Monitor** | Real-time CPU %, RAM used/total, Disk %, Battery & AC status, live Network ↓/↑ speeds + SVG sparklines | `psutil` stateful sampler | ✅ Phase 1 |
| **WSL2 & Standby RAM Reclaimer** | Detects `vmmem` / `vmmemWSL` usage & active distros; 1-click working-set trim or safe confirmed `wsl --shutdown` | `psutil` + Win32 `EmptyWorkingSet` + `wsl.exe` | ✅ Phase 1 |
| **Dev Port Killer** | Scans live listening TCP ports, highlights dev ports (`3000`, `5173`, `8000`, `8080`, `5432`, etc.), 1-click process termination with self/system guards | `psutil.net_connections(kind="inet")` | ✅ Phase 1 |
| **Focus / Battery Mode Toggle** | 1-click switch between High Performance & Power Saver, persisting previous plan GUID for clean restore | Native `powercfg` + JSON state | ✅ Phase 1 |
| **Native Windows Tray + CLI** | Glossy Liquid Glass tray orb with quick actions, plus `--web-only` and `--status` CLI modes | `pystray` + `Pillow` + `uvicorn` | ✅ Phase 1 |

---

## Architecture

```mermaid
flowchart LR
    Tray["Native Windows Tray\n(pystray + Pillow)"] -->|Opens / Quick Actions| UI["Liquid Glass Popover UI\n(Vanilla HTML/CSS/JS\nbackdrop-filter: blur 24px)"]
    CLI["CLI Entrypoint\n(winbar / --web-only / --status)"] --> API["Local FastAPI Server\n(127.0.0.1:41920)"]
    UI -->|Live JSON Poll & POST| API

    subgraph Core["WinBar Core Modules (Zero Electron)"]
        API --> MON["monitor.py\nCPU · RAM · Disk · Batt · Net"]
        API --> WSL["wsl.py\nvmmem Detector · Win32 Trim · wsl --shutdown"]
        API --> PORTS["ports.py\nTCP Port Scanner · Safe PID Killer"]
        API --> PWR["power.py\npowercfg Switcher · State Restore"]
    end
```

---

## Quick Start (1-Command Install & Run)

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
| `winbar --status` | Prints a crisp one-shot telemetry summary (CPU, RAM, Disk, Battery, Network, WSL2, Power Plan, Dev Ports) and exits with code `0`. |
| `python -m winbar --status` | Module-mode equivalent of `winbar --status`. |

---

## Roadmap

### Phase 1 — Core MVP (Complete)
- [x] Native Windows system tray icon (`pystray` + `Pillow`)
- [x] Translucent Liquid Glass local dashboard (`127.0.0.1`, zero Electron)
- [x] Live CPU, RAM, Disk, Battery, and Network speed mini-monitor with sparklines
- [x] WSL2 `vmmem` detector, Win32 working-set RAM trimmer, and confirmed `wsl --shutdown`
- [x] Dev Port Killer with common dev port tagging and protected PID guards
- [x] Focus / Battery Mode toggle via `powercfg` with clean previous-plan restore
- [x] CLI `--status` & `--web-only` modes + automated `pytest` suite

### Phase 2 — Native Popover & Developer Ergonomics
- [ ] Frameless Win32 / WebView2 anchored tray popover with native Windows 11 Acrylic/Mica blur
- [ ] Global hotkey (`Win + Shift + B`) to summon/dismiss the Liquid Glass HUD
- [ ] Clipboard history snippets & quick JSON/JWT formatter tile
- [ ] Docker Desktop container quick-stop & disk bloat indicator
- [ ] Start-with-Windows toggle (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`)

### Phase 3 — Power User Ecosystem & Packaging
- [ ] Single-file portable `.exe` and Winget (`winget install winbar`) distribution
- [ ] GPU utilization & VRAM telemetry (NVIDIA NVML / Windows Performance Counters)
- [ ] Custom plugin tiles via lightweight Python entrypoints
- [ ] Focus Mode automation hooks (Do Not Disturb, mute Slack/Teams, pause OneDrive sync)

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
