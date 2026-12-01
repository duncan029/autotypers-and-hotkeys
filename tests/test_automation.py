"""Unit tests for autotyper core state, file handling, and easing helpers."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import autotyper


class AutoTyperTests(unittest.TestCase):
    def test_profile_application_updates_config(self):
        cfg = autotyper.TypingConfig()
        cfg.apply_profile(autotyper.TypingProfile.RELAXED_WRITER)
        self.assertEqual(cfg.wpm, 60)
        self.assertEqual(cfg.correction_chance, 0.05)

    def test_state_save_load_and_clear_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "state.json"
            state = autotyper.AutoTyperState(state_path=state_file)
            state.current_pos = 42
            state.total_chars = 120
            state.window_title = "Editor"
            state.window_pid = 1234
            state.file_path = "sample.txt"
            state.config.wpm = 95
            state.config.profile = autotyper.TypingProfile.CUSTOM
            state.save()

            loaded = autotyper.AutoTyperState(state_path=state_file)
            self.assertTrue(loaded.load())
            self.assertEqual(loaded.current_pos, 42)
            self.assertEqual(loaded.total_chars, 120)
            self.assertEqual(loaded.window_title, "Editor")
            self.assertEqual(loaded.config.wpm, 95)
            self.assertEqual(loaded.config.profile, autotyper.TypingProfile.CUSTOM)

            loaded.clear()
            self.assertFalse(state_file.exists())

    def test_file_handler_rejects_binary_and_reads_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            text_file = tmp_dir / "note.txt"
            text_file.write_text("def hello():\n    return 'world'\n", encoding="utf-8")
            self.assertIn("def hello", autotyper.FileHandler.read_text_file(text_file))

            bin_file = tmp_dir / "data.bin"
            bin_file.write_bytes(b"\x00\x01\x02\x03")
            with self.assertRaises(ValueError):
                autotyper.FileHandler.read_text_file(bin_file)

    def test_calculate_delay_stays_within_bounds(self):
        cfg = autotyper.TypingConfig(wpm=100, min_pause=0.04, max_pause=0.20)
        for _ in range(50):
            delay = autotyper.KeyboardEmulator.calculate_delay(cfg)
            self.assertGreaterEqual(delay, cfg.min_pause)
            self.assertLessEqual(delay, cfg.max_pause)

    def test_ease_in_out_quad_without_live_qt_dependency(self):
        # Provide minimal Qt stubs if PyQt6 is not installed in the test environment.
        if "PyQt6" not in sys.modules:
            qt_pkg = types.ModuleType("PyQt6")
            qt_core = types.ModuleType("PyQt6.QtCore")
            qt_widgets = types.ModuleType("PyQt6.QtWidgets")
            qt_core.QObject = object
            qt_core.QThread = object
            qt_core.pyqtSignal = lambda *a, **kw: None
            for name in (
                "QApplication",
                "QCheckBox",
                "QComboBox",
                "QGroupBox",
                "QHBoxLayout",
                "QInputDialog",
                "QLabel",
                "QMainWindow",
                "QMessageBox",
                "QPushButton",
                "QVBoxLayout",
                "QWidget",
            ):
                setattr(qt_widgets, name, object)
            sys.modules["PyQt6"] = qt_pkg
            sys.modules["PyQt6.QtCore"] = qt_core
            sys.modules["PyQt6.QtWidgets"] = qt_widgets

        import autoscroller

        self.assertAlmostEqual(autoscroller.ease_in_out_quad(0.0), 0.0)
        self.assertAlmostEqual(autoscroller.ease_in_out_quad(0.5), 0.5)
        self.assertAlmostEqual(autoscroller.ease_in_out_quad(1.0), 1.0)


if __name__ == "__main__":
    unittest.main()
