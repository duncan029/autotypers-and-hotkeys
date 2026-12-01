"""Windows-specific window inspection and keyboard input helpers."""

from __future__ import annotations

import logging
import sys

try:
    import win32api
    import win32con
    import win32gui
    import win32process
except ImportError:  # pragma: no cover - non-Windows or missing pywin32
    win32api = None
    win32con = None
    win32gui = None
    win32process = None

try:
    import keyboard
except ImportError:  # pragma: no cover - optional in test environments
    keyboard = None


logger = logging.getLogger(__name__)


class PlatformWindows:
    """Thin wrapper over Win32 GUI APIs and the keyboard library."""

    @staticmethod
    def ensure_supported() -> None:
        if sys.platform != "win32":
            raise RuntimeError("Windows desktop automation requires a Windows host.")
        if win32gui is None or win32process is None:
            raise RuntimeError("pywin32 is required. Install with: pip install pywin32")
        if keyboard is None:
            raise RuntimeError("keyboard is required. Install with: pip install keyboard")

    @staticmethod
    def get_foreground_window_info() -> tuple[str, int]:
        """Return (window_title, pid) for the active foreground window."""
        if win32gui is None or win32process is None:
            return "", 0
        try:
            hwnd = win32gui.GetForegroundWindow()
            title = win32gui.GetWindowText(hwnd)
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            return title, int(pid)
        except Exception as exc:
            logger.error("Failed to read foreground window: %s", exc)
            return "", 0

    @staticmethod
    def type_character(char: str) -> None:
        """Send a single keystroke or character via the keyboard library."""
        if keyboard is None:
            raise RuntimeError("keyboard library is not installed.")
        try:
            if char == "\n":
                keyboard.press_and_release("enter")
            elif char == "\t":
                keyboard.press_and_release("tab")
            elif char == "\b":
                keyboard.press_and_release("backspace")
            else:
                keyboard.write(char, delay=0)
        except Exception as exc:
            logger.error("Failed to dispatch key '%r': %s", char, exc)

    @staticmethod
    def register_hotkey(combination: str, callback) -> None:
        """Register a global key combination using keyboard.add_hotkey."""
        if keyboard is None:
            return
        keyboard.add_hotkey(combination, callback)

    @staticmethod
    def clear_hotkeys() -> None:
        """Remove all registered global hotkeys safely."""
        if keyboard is None:
            return
        try:
            keyboard.unhook_all_hotkeys()
        except Exception:
            try:
                keyboard.unhook_all()
            except Exception:
                pass
