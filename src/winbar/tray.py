"""Native Windows system tray integration using pystray + Pillow."""

from __future__ import annotations

import threading
import webbrowser
from typing import Callable

from PIL import Image, ImageDraw
import pystray

from winbar.caffeine import CaffeineManager
from winbar.clipboard import ClipboardManager
from winbar.ocr import capture_and_ocr
from winbar.power import PowerManager
from winbar.wsl import reclaim_memory


def create_tray_icon_image(size: int = 64) -> Image.Image:
    """Render a crisp Liquid Glass translucent orb icon for the Windows system tray."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Outer glowing cyan-indigo glass ring
    pad = 4
    draw.ellipse(
        (pad, pad, size - pad, size - pad),
        fill=(18, 32, 62, 235),
        outline=(96, 212, 255, 255),
        width=4,
    )
    # Inner translucent liquid highlight
    draw.ellipse(
        (pad + 8, pad + 8, size - pad - 8, size - pad - 8),
        fill=(42, 132, 245, 210),
    )
    # Specular glass sheen at top-left
    draw.ellipse(
        (pad + 12, pad + 10, size // 2 + 4, size // 2 - 2),
        fill=(220, 246, 255, 190),
    )
    # Minimal W bar motif in the center-bottom
    bar_y = int(size * 0.56)
    draw.rounded_rectangle(
        (int(size * 0.28), bar_y, int(size * 0.72), bar_y + 7),
        radius=3,
        fill=(255, 255, 255, 245),
    )
    return img


class WinBarTray:
    """Native Windows tray controller paired with the local Liquid Glass dashboard."""

    def __init__(
        self,
        dashboard_url: str,
        power_manager: PowerManager | None = None,
        caffeine_manager: CaffeineManager | None = None,
        clipboard_manager: ClipboardManager | None = None,
        on_quit: Callable[[], None] | None = None,
    ) -> None:
        self.dashboard_url = dashboard_url
        self.power_manager = power_manager or PowerManager()
        self.caffeine_manager = caffeine_manager or CaffeineManager()
        self.clipboard_manager = clipboard_manager
        self.on_quit = on_quit
        self._icon: pystray.Icon | None = None

    def _open_dashboard(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        webbrowser.open(self.dashboard_url)

    def _toggle_focus(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        threading.Thread(
            target=self.power_manager.toggle_mode,
            args=("focus",),
            daemon=True,
        ).start()

    def _toggle_battery(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        threading.Thread(
            target=self.power_manager.toggle_mode,
            args=("battery",),
            daemon=True,
        ).start()

    def _reclaim_standby(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        threading.Thread(
            target=reclaim_memory,
            kwargs={"shutdown_wsl": False},
            daemon=True,
        ).start()

    def _shutdown_wsl(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        threading.Thread(
            target=reclaim_memory,
            kwargs={"shutdown_wsl": True},
            daemon=True,
        ).start()

    def _toggle_caffeine(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        def _run() -> None:
            if self.caffeine_manager.get_status().get("active"):
                self.caffeine_manager.disable()
            else:
                self.caffeine_manager.enable(duration_minutes=0)

        threading.Thread(target=_run, daemon=True).start()

    def _quick_ocr(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        threading.Thread(
            target=capture_and_ocr,
            kwargs={"mode": "full", "clipboard_manager": self.clipboard_manager},
            daemon=True,
        ).start()

    def _quit(self, icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        icon.stop()
        if self.on_quit:
            self.on_quit()

    def build_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem("Open Liquid Glass Dashboard", self._open_dashboard, default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Toggle Focus Mode (High Perf)", self._toggle_focus),
            pystray.MenuItem("Toggle Battery Mode (Saver)", self._toggle_battery),
            pystray.MenuItem("Toggle Caffeine (Keep Awake)", self._toggle_caffeine),
            pystray.MenuItem("1-Click Screen OCR -> Clipboard", self._quick_ocr),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Reclaim Standby RAM", self._reclaim_standby),
            pystray.MenuItem("Shutdown WSL2 (Free vmmem)", self._shutdown_wsl),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit WinBar", self._quit),
        )

    def run(self) -> None:
        """Start the native system tray event loop (blocks until Quit)."""
        self._icon = pystray.Icon(
            name="winbar",
            icon=create_tray_icon_image(),
            title="WinBar — Liquid Glass Toolkit",
            menu=self.build_menu(),
        )
        self._icon.run()
