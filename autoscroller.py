import sys
import json
import time
import random
import win32gui
import win32con
import win32api
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QComboBox, QCheckBox, QGroupBox, QMessageBox,
    QInputDialog
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QObject

# Configuration defaults
DEFAULT_SETTINGS = {
    "start_delay": 3,        # minutes
    "scroll_interval": 3,    # minutes
    "enable_jitter": True,
    "detect_limits": False,
    "window_title": ""
}

class ScrollerWorker(QObject):
    """Worker object that handles the scrolling automation"""
    status_update = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.running = True
        self.paused = False
        self.hwnd = 0
        self.scroll_duration = 5  # seconds for each scroll direction
        self.scroll_steps = 500   # steps for 5 seconds scrolling (100 steps/sec)

    def run(self):
        """Main scrolling loop"""
        try:
            # Initial start delay
            delay_seconds = self.settings["start_delay"] * 60
            while delay_seconds > 0 and self.running:
                self.status_update.emit(f"Starting in {delay_seconds} sec")
                time.sleep(1)
                delay_seconds -= 1
                while self.paused and self.running:
                    time.sleep(0.1)

            while self.running:
                # Scroll up
                self.status_update.emit("Scrolling UP")
                self.scroll_direction('up')
                if not self.running:
                    break
                
                # Scroll down
                self.status_update.emit("Scrolling DOWN")
                self.scroll_direction('down')
                if not self.running:
                    break
                
                # Pause between cycles
                interval_seconds = self.settings["scroll_interval"] * 60
                while interval_seconds > 0 and self.running:
                    self.status_update.emit(f"Pausing: {interval_seconds} sec")
                    time.sleep(1)
                    interval_seconds -= 1
                    while self.paused and self.running:
                        time.sleep(0.1)
            
            self.status_update.emit("Stopped")
        except Exception as e:
            self.status_update.emit(f"Error: {str(e)}")
        finally:
            self.finished.emit()

    def scroll_direction(self, direction):
        """Scroll in specified direction with smooth easing and jitter"""
        # Find browser window
        self.hwnd = self.find_browser_window()
        if not self.hwnd:
            self.status_update.emit("Browser window not found")
            return
        
        # Calculate scroll parameters
        steps = self.scroll_steps
        total_delta = 6000  # Total scroll units for 5 seconds
        base_delta = total_delta / steps
        jitter_enabled = self.settings["enable_jitter"]
        
        # Precompute easing factors
        factors = [self.ease_in_out_quad(i / steps) for i in range(steps)]
        total_factor = sum(factors)
        normalized_factors = [f * steps / total_factor for f in factors]
        
        for i in range(steps):
            if not self.running:
                break
            while self.paused and self.running:
                time.sleep(0.1)
            
            # Calculate delta with easing and jitter
            delta = base_delta * normalized_factors[i]
            if jitter_enabled:
                jitter = random.uniform(0.8, 1.2)  # ±20% jitter
                delta *= jitter
            
            # Apply direction
            if direction == 'down':
                delta = -delta
            
            # Send scroll event
            self.send_scroll_event(int(delta))
            time.sleep(0.01)  # 10ms between steps

    def find_browser_window(self):
        """Find target browser window handle"""
        target_title = self.settings.get("window_title", "")
        if target_title:
            return win32gui.FindWindow(None, target_title)
        return 0

    def send_scroll_event(self, delta):
        """Send scroll event to browser window"""
        if not self.hwnd or not win32gui.IsWindow(self.hwnd):
            return False

        # Get window position
        try:
            rect = win32gui.GetWindowRect(self.hwnd)
            center_x = (rect[0] + rect[2]) // 2
            center_y = (rect[1] + rect[3]) // 2
        except:
            return False

        # Prepare scroll message
        wparam = delta << 16
        lparam = center_y << 16 | center_x
        win32api.SendMessage(self.hwnd, win32con.WM_MOUSEWHEEL, wparam, lparam)
        return True

    def ease_in_out_quad(self, t):
        """Easing function for smooth scrolling"""
        if t < 0.5:
            return 2 * t * t
        return -1 + (4 - 2 * t) * t

    def stop(self):
        """Stop the scrolling"""
        self.running = False

    def pause(self):
        """Pause scrolling"""
        self.paused = True
        self.status_update.emit("Paused")

    def resume(self):
        """Resume scrolling"""
        self.paused = False
        self.status_update.emit("Resumed")

class AutoScrollerGUI(QMainWindow):
    """Main application GUI"""
    def __init__(self):
        super().__init__()
        self.scroller_thread = None
        self.worker = None
        self.settings = self.load_settings()
        self.init_ui()
        self.setWindowTitle("Webpage Auto-Scroller")
        self.resize(400, 300)

    def init_ui(self):
        """Initialize UI components"""
        main_widget = QWidget()
        layout = QVBoxLayout()
        main_widget.setLayout(layout)
        self.setCentralWidget(main_widget)

        # Settings group
        settings_group = QGroupBox("Settings")
        settings_layout = QVBoxLayout()
        settings_group.setLayout(settings_layout)

        # Start delay
        delay_layout = QHBoxLayout()
        delay_layout.addWidget(QLabel("Start Delay (min):"))
        self.delay_combo = QComboBox()
        self.delay_combo.addItems([str(i) for i in range(0, 11)])
        self.delay_combo.setCurrentText(str(self.settings["start_delay"]))
        delay_layout.addWidget(self.delay_combo)
        settings_layout.addLayout(delay_layout)

        # Scroll interval
        interval_layout = QHBoxLayout()
        interval_layout.addWidget(QLabel("Scroll Interval (min):"))
        self.interval_combo = QComboBox()
        self.interval_combo.addItems([str(i) for i in range(1, 31)])
        self.interval_combo.setCurrentText(str(self.settings["scroll_interval"]))
        interval_layout.addWidget(self.interval_combo)
        settings_layout.addLayout(interval_layout)

        # Checkboxes
        self.jitter_check = QCheckBox("Enable Human-like Jitter")
        self.jitter_check.setChecked(self.settings["enable_jitter"])
        settings_layout.addWidget(self.jitter_check)

        self.limits_check = QCheckBox("Detect Scroll Limits Automatically")
        self.limits_check.setChecked(self.settings["detect_limits"])
        settings_layout.addWidget(self.limits_check)

        layout.addWidget(settings_group)

        # Target window
        window_group = QGroupBox("Target Browser Window")
        window_layout = QVBoxLayout()
        window_group.setLayout(window_layout)
        
        self.window_label = QLabel("No window selected")
        if self.settings["window_title"]:
            title = self.settings["window_title"]
            self.window_label.setText(title[:50] + "..." if len(title) > 50 else title)
        window_layout.addWidget(self.window_label)
        
        self.select_btn = QPushButton("Select Browser Window")
        self.select_btn.clicked.connect(self.select_window)
        window_layout.addWidget(self.select_btn)
        
        layout.addWidget(window_group)

        # Status and controls
        status_layout = QHBoxLayout()
        self.status_label = QLabel("Ready")
        status_layout.addWidget(self.status_label)
        layout.addLayout(status_layout)

        # Control buttons
        btn_layout = QHBoxLayout()
        self.start_btn = QPushButton("Start")
        self.start_btn.clicked.connect(self.toggle_scrolling)
        btn_layout.addWidget(self.start_btn)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.pause_btn.setEnabled(False)
        btn_layout.addWidget(self.pause_btn)

        layout.addLayout(btn_layout)

    def select_window(self):
        """Select a browser window for scrolling"""
        windows = self.get_browser_windows()
        if not windows:
            QMessageBox.warning(self, "No Windows", "No browser windows found!")
            return
        
        if len(windows) == 1:
            title, hwnd = windows[0]
            self.set_target_window(title, hwnd)
        else:
            titles = [title for title, _ in windows]
            selected, ok = QInputDialog.getItem(
                self, "Select Window", "Browser Windows:", titles, 0, False
            )
            if ok and selected:
                for title, hwnd in windows:
                    if title == selected:
                        self.set_target_window(title, hwnd)
                        break

    def get_browser_windows(self):
        """Get all visible browser windows"""
        windows = []
        
        def enum_windows_callback(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd)
                if title and self.is_browser_window(title, hwnd):
                    windows.append((title, hwnd))
        
        win32gui.EnumWindows(enum_windows_callback, None)
        return windows

    def is_browser_window(self, title, hwnd):
        """Check if window is from a supported browser"""
        # Skip windows without titles
        if not title or title == "Program Manager":
            return False
        
        # Check class name for browsers
        class_name = win32gui.GetClassName(hwnd)
        browser_classes = [
            "Chrome_WidgetWin_1",
            "MozillaWindowClass",
            "ApplicationFrameWindow",
            "Edge_WidgetWin_1"
        ]
        return class_name in browser_classes

    def set_target_window(self, title, hwnd):
        """Set the target window for scrolling"""
        self.settings["window_title"] = title
        self.window_label.setText(title[:50] + "..." if len(title) > 50 else title)

    def toggle_scrolling(self):
        """Start or stop the scrolling automation"""
        if self.scroller_thread and self.scroller_thread.isRunning():
            self.stop_scrolling()
        else:
            self.start_scrolling()

    def start_scrolling(self):
        """Start the scrolling automation"""
        # Validate window selection
        if not self.settings["window_title"]:
            QMessageBox.warning(self, "No Window", "Please select a browser window first!")
            return
        
        # Update settings from UI
        self.settings.update({
            "start_delay": int(self.delay_combo.currentText()),
            "scroll_interval": int(self.interval_combo.currentText()),
            "enable_jitter": self.jitter_check.isChecked(),
            "detect_limits": self.limits_check.isChecked()
        })
        
        # Create and start thread
        self.scroller_thread = QThread()
        self.worker = ScrollerWorker(self.settings)
        self.worker.moveToThread(self.scroller_thread)
        self.scroller_thread.started.connect(self.worker.run)
        self.worker.status_update.connect(self.update_status)
        self.worker.finished.connect(self.thread_finished)
        self.worker.finished.connect(self.scroller_thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.scroller_thread.finished.connect(self.scroller_thread.deleteLater)
        self.scroller_thread.start()
        
        # Update UI
        self.start_btn.setText("Stop")
        self.pause_btn.setEnabled(True)
        self.pause_btn.setText("Pause")
        self.update_controls(False)

    def stop_scrolling(self):
        """Stop the scrolling automation"""
        if self.worker:
            self.worker.stop()
        if self.scroller_thread:
            self.scroller_thread.quit()
            self.scroller_thread.wait()
        self.thread_finished()

    def toggle_pause(self):
        """Toggle pause/resume of scrolling"""
        if self.worker:
            if self.worker.paused:
                self.worker.resume()
                self.pause_btn.setText("Pause")
            else:
                self.worker.pause()
                self.pause_btn.setText("Resume")

    def thread_finished(self):
        """Clean up after thread finishes"""
        self.start_btn.setText("Start")
        self.pause_btn.setEnabled(False)
        self.pause_btn.setText("Pause")
        self.update_controls(True)
        self.scroller_thread = None
        self.worker = None

    def update_status(self, message):
        """Update status display"""
        self.status_label.setText(message)

    def update_controls(self, enabled):
        """Enable/disable configuration controls"""
        self.delay_combo.setEnabled(enabled)
        self.interval_combo.setEnabled(enabled)
        self.jitter_check.setEnabled(enabled)
        self.limits_check.setEnabled(enabled)
        self.select_btn.setEnabled(enabled)

    def closeEvent(self, event):
        """Handle window close event"""
        self.stop_scrolling()
        self.save_settings()
        event.accept()

    def load_settings(self):
        """Load settings from config file"""
        try:
            with open("autoscroller_config.json", "r") as f:
                return {**DEFAULT_SETTINGS, **json.load(f)}
        except:
            return DEFAULT_SETTINGS.copy()

    def save_settings(self):
        """Save settings to config file"""
        with open("autoscroller_config.json", "w") as f:
            json.dump(self.settings, f)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = AutoScrollerGUI()
    window.show()
    sys.exit(app.exec())