"""Windows browser window auto-scroller utility built with PyQt6 and Win32 messages."""

from __future__ import annotations

import json
from pathlib import Path
import random
import sys
import time

try:
    import win32api
    import win32con
    import win32gui
except ImportError:  # pragma: no cover - non-Windows or test environment
    win32api = None
    win32con = None
    win32gui = None

from PyQt6.QtCore import QObject, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


DEFAULT_SETTINGS = {
    "start_delay": 1,
    "scroll_interval": 3,
    "enable_jitter": True,
    "window_title": "",
}
CONFIG_PATH = Path("autoscroller_config.json")


def ease_in_out_quad(t: float) -> float:
    """Quadratic ease-in-out curve for smooth scroll velocity."""
    if t < 0.5:
        return 2.0 * t * t
    return -1.0 + (4.0 - 2.0 * t) * t


class ScrollerWorker(QObject):
    """Background worker sending eased WM_MOUSEWHEEL events to a target window."""

    status_update = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, settings: dict, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.running = True
        self.paused = False
        self.hwnd = 0
        self.scroll_steps = 500

    def run(self) -> None:
        try:
            delay_seconds = int(self.settings["start_delay"]) * 60
            while delay_seconds > 0 and self.running:
                self.status_update.emit(f"Starting in {delay_seconds}s")
                time.sleep(1)
                delay_seconds -= 1
                while self.paused and self.running:
                    time.sleep(0.1)

            while self.running:
                self.status_update.emit("Scrolling up")
                self.scroll_direction("up")
                if not self.running:
                    break

                self.status_update.emit("Scrolling down")
                self.scroll_direction("down")
                if not self.running:
                    break

                interval_seconds = int(self.settings["scroll_interval"]) * 60
                while interval_seconds > 0 and self.running:
                    self.status_update.emit(f"Next cycle in {interval_seconds}s")
                    time.sleep(1)
                    interval_seconds -= 1
                    while self.paused and self.running:
                        time.sleep(0.1)

            self.status_update.emit("Stopped")
        except Exception as exc:
            self.status_update.emit(f"Error: {exc}")
        finally:
            self.finished.emit()

    def scroll_direction(self, direction: str) -> None:
        self.hwnd = self.find_browser_window()
        if not self.hwnd:
            self.status_update.emit("Target browser window not found")
            return

        steps = self.scroll_steps
        total_delta = 6000
        base_delta = total_delta / steps
        jitter_enabled = bool(self.settings.get("enable_jitter", True))

        factors = [ease_in_out_quad(i / steps) for i in range(steps)]
        total_factor = sum(factors) or 1.0
        normalized = [f * steps / total_factor for f in factors]

        for i in range(steps):
            if not self.running:
                break
            while self.paused and self.running:
                time.sleep(0.1)

            delta = base_delta * normalized[i]
            if jitter_enabled:
                delta *= random.uniform(0.8, 1.2)
            if direction == "down":
                delta = -delta

            self.send_scroll_event(int(delta))
            time.sleep(0.01)

    def find_browser_window(self) -> int:
        if win32gui is None:
            return 0
        target_title = self.settings.get("window_title", "")
        if target_title:
            return win32gui.FindWindow(None, target_title)
        return 0

    def send_scroll_event(self, delta: int) -> bool:
        if win32gui is None or win32api is None or win32con is None:
            return False
        if not self.hwnd or not win32gui.IsWindow(self.hwnd):
            return False
        try:
            rect = win32gui.GetWindowRect(self.hwnd)
            center_x = (rect[0] + rect[2]) // 2
            center_y = (rect[1] + rect[3]) // 2
        except Exception:
            return False

        wparam = (delta & 0xFFFF) << 16
        lparam = ((center_y & 0xFFFF) << 16) | (center_x & 0xFFFF)
        win32api.SendMessage(self.hwnd, win32con.WM_MOUSEWHEEL, wparam, lparam)
        return True

    def stop(self) -> None:
        self.running = False

    def pause(self) -> None:
        self.paused = True
        self.status_update.emit("Paused")

    def resume(self) -> None:
        self.paused = False
        self.status_update.emit("Resumed")


class AutoScrollerGUI(QMainWindow):
    """Main PyQt6 window for configuring and running AutoScroller."""

    def __init__(self):
        super().__init__()
        self.scroller_thread: QThread | None = None
        self.worker: ScrollerWorker | None = None
        self.settings = self.load_settings()
        self.setWindowTitle("Browser Auto-Scroller")
        self.resize(400, 280)
        self._init_ui()

    def _init_ui(self) -> None:
        main_widget = QWidget()
        layout = QVBoxLayout(main_widget)
        self.setCentralWidget(main_widget)

        settings_group = QGroupBox("Scroll Settings")
        settings_layout = QVBoxLayout(settings_group)

        delay_layout = QHBoxLayout()
        delay_layout.addWidget(QLabel("Start Delay (min):"))
        self.delay_combo = QComboBox()
        self.delay_combo.addItems([str(i) for i in range(0, 11)])
        self.delay_combo.setCurrentText(str(self.settings["start_delay"]))
        delay_layout.addWidget(self.delay_combo)
        settings_layout.addLayout(delay_layout)

        interval_layout = QHBoxLayout()
        interval_layout.addWidget(QLabel("Scroll Interval (min):"))
        self.interval_combo = QComboBox()
        self.interval_combo.addItems([str(i) for i in range(1, 31)])
        self.interval_combo.setCurrentText(str(self.settings["scroll_interval"]))
        interval_layout.addWidget(self.interval_combo)
        settings_layout.addLayout(interval_layout)

        self.jitter_check = QCheckBox("Enable scroll jitter")
        self.jitter_check.setChecked(bool(self.settings["enable_jitter"]))
        settings_layout.addWidget(self.jitter_check)
        layout.addWidget(settings_group)

        window_group = QGroupBox("Target Browser Window")
        window_layout = QVBoxLayout(window_group)
        title = self.settings.get("window_title") or "No window selected"
        self.window_label = QLabel(title[:50] + "..." if len(title) > 50 else title)
        window_layout.addWidget(self.window_label)

        self.select_btn = QPushButton("Select Browser Window")
        self.select_btn.clicked.connect(self.select_window)
        window_layout.addWidget(self.select_btn)
        layout.addWidget(window_group)

        self.status_label = QLabel("Ready")
        layout.addWidget(self.status_label)

        btn_layout = QHBoxLayout()
        self.start_btn = QPushButton("Start")
        self.start_btn.clicked.connect(self.toggle_scrolling)
        btn_layout.addWidget(self.start_btn)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.pause_btn.setEnabled(False)
        btn_layout.addWidget(self.pause_btn)
        layout.addLayout(btn_layout)

    def select_window(self) -> None:
        windows = self.get_browser_windows()
        if not windows:
            QMessageBox.warning(self, "No Windows", "No open browser windows were found.")
            return

        if len(windows) == 1:
            title, _ = windows[0]
            self.set_target_window(title)
            return

        titles = [title for title, _ in windows]
        selected, ok = QInputDialog.getItem(self, "Select Window", "Browser Windows:", titles, 0, False)
        if ok and selected:
            self.set_target_window(selected)

    def get_browser_windows(self) -> list[tuple[str, int]]:
        if win32gui is None:
            return []
        windows: list[tuple[str, int]] = []

        def enum_callback(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd)
                if title and self.is_browser_window(title, hwnd):
                    windows.append((title, hwnd))

        win32gui.EnumWindows(enum_callback, None)
        return windows

    @staticmethod
    def is_browser_window(title: str, hwnd: int) -> bool:
        if not title or title == "Program Manager" or win32gui is None:
            return False
        class_name = win32gui.GetClassName(hwnd)
        return class_name in {
            "Chrome_WidgetWin_1",
            "MozillaWindowClass",
            "ApplicationFrameWindow",
            "Edge_WidgetWin_1",
        }

    def set_target_window(self, title: str) -> None:
        self.settings["window_title"] = title
        self.window_label.setText(title[:50] + "..." if len(title) > 50 else title)

    def toggle_scrolling(self) -> None:
        if self.scroller_thread and self.scroller_thread.isRunning():
            self.stop_scrolling()
        else:
            self.start_scrolling()

    def start_scrolling(self) -> None:
        if not self.settings.get("window_title"):
            QMessageBox.warning(self, "No Window", "Select a browser window first.")
            return

        self.settings.update(
            {
                "start_delay": int(self.delay_combo.currentText()),
                "scroll_interval": int(self.interval_combo.currentText()),
                "enable_jitter": self.jitter_check.isChecked(),
            }
        )

        self.scroller_thread = QThread()
        self.worker = ScrollerWorker(self.settings)
        self.worker.moveToThread(self.scroller_thread)
        self.scroller_thread.started.connect(self.worker.run)
        self.worker.status_update.connect(self.status_label.setText)
        self.worker.finished.connect(self.thread_finished)
        self.worker.finished.connect(self.scroller_thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.scroller_thread.finished.connect(self.scroller_thread.deleteLater)
        self.scroller_thread.start()

        self.start_btn.setText("Stop")
        self.pause_btn.setEnabled(True)
        self.pause_btn.setText("Pause")
        self._set_controls_enabled(False)

    def stop_scrolling(self) -> None:
        if self.worker:
            self.worker.stop()
        if self.scroller_thread:
            self.scroller_thread.quit()
            self.scroller_thread.wait(2000)
        self.thread_finished()

    def toggle_pause(self) -> None:
        if not self.worker:
            return
        if self.worker.paused:
            self.worker.resume()
            self.pause_btn.setText("Pause")
        else:
            self.worker.pause()
            self.pause_btn.setText("Resume")

    def thread_finished(self) -> None:
        self.start_btn.setText("Start")
        self.pause_btn.setEnabled(False)
        self.pause_btn.setText("Pause")
        self._set_controls_enabled(True)
        self.scroller_thread = None
        self.worker = None

    def _set_controls_enabled(self, enabled: bool) -> None:
        self.delay_combo.setEnabled(enabled)
        self.interval_combo.setEnabled(enabled)
        self.jitter_check.setEnabled(enabled)
        self.select_btn.setEnabled(enabled)

    def closeEvent(self, event) -> None:
        self.stop_scrolling()
        self.save_settings()
        event.accept()

    @staticmethod
    def load_settings() -> dict:
        if CONFIG_PATH.exists():
            try:
                loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                return {**DEFAULT_SETTINGS, **loaded}
            except Exception:
                pass
        return DEFAULT_SETTINGS.copy()

    def save_settings(self) -> None:
        CONFIG_PATH.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")


def main() -> None:
    app = QApplication(sys.argv)
    window = AutoScrollerGUI()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
