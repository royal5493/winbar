"""Modular WinBar plugin & widget architecture."""

from winbar.plugins.base import WinBarPlugin
from winbar.plugins.builtins import OllamaPlugin, PomodoroPlugin, QuickNotesPlugin
from winbar.plugins.manager import PluginManager

__all__ = [
    "WinBarPlugin",
    "PluginManager",
    "PomodoroPlugin",
    "OllamaPlugin",
    "QuickNotesPlugin",
]
