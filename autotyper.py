"""Windows desktop text-entry automation utility with profiles, pause/resume, and window lock."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import logging
import os
from pathlib import Path
import queue
import random
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
except ImportError:
    DND_FILES = None
    TkinterDnD = None

from platform_windows import PlatformWindows


logger = logging.getLogger(__name__)


class TypingProfile(Enum):
    FAST_CODER = "Fast Coder"
    RELAXED_WRITER = "Relaxed Writer"
    CUSTOM = "Custom"


@dataclass
class TypingConfig:
    wpm: int = 80
    correction_chance: float = 0.02
    min_pause: float = 0.04
    max_pause: float = 0.20
    keyword_pause_min: float = 0.30
    keyword_pause_max: float = 1.20
    profile: TypingProfile = TypingProfile.FAST_CODER

    def apply_profile(self, profile: TypingProfile) -> None:
        self.profile = profile
        if profile == TypingProfile.FAST_CODER:
            self.wpm = 80
            self.correction_chance = 0.02
            self.min_pause = 0.04
            self.max_pause = 0.15
        elif profile == TypingProfile.RELAXED_WRITER:
            self.wpm = 60
            self.correction_chance = 0.05
            self.min_pause = 0.10
            self.max_pause = 0.30


class AutoTyperState:
    """Stores resumable typing state in a local JSON file."""

    def __init__(self, state_path: str | Path = "autotyper_state.json"):
        self.state_path = Path(state_path)
        self.current_pos = 0
        self.total_chars = 0
        self.window_title = ""
        self.window_pid = 0
        self.file_path = ""
        self.config = TypingConfig()
        self.active = False
        self.paused = False

    def save(self) -> None:
        payload = {
            "current_pos": self.current_pos,
            "total_chars": self.total_chars,
            "window_title": self.window_title,
            "window_pid": self.window_pid,
            "file_path": self.file_path,
            "config": {
                "wpm": self.config.wpm,
                "correction_chance": self.config.correction_chance,
                "keyword_pause_min": self.config.keyword_pause_min,
                "keyword_pause_max": self.config.keyword_pause_max,
                "profile": self.config.profile.name,
            },
        }
        self.state_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def load(self) -> bool:
        if not self.state_path.exists():
            return False
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
            self.current_pos = int(payload["current_pos"])
            self.total_chars = int(payload["total_chars"])
            self.window_title = str(payload.get("window_title", ""))
            self.window_pid = int(payload.get("window_pid", 0))
            self.file_path = str(payload.get("file_path", ""))
            cfg = payload.get("config", {})
            self.config.wpm = int(cfg.get("wpm", self.config.wpm))
            self.config.correction_chance = float(
                cfg.get("correction_chance", self.config.correction_chance)
            )
            self.config.keyword_pause_min = float(
                cfg.get("keyword_pause_min", self.config.keyword_pause_min)
            )
            self.config.keyword_pause_max = float(
                cfg.get("keyword_pause_max", self.config.keyword_pause_max)
            )
            profile_name = cfg.get("profile", "FAST_CODER")
            self.config.profile = TypingProfile[profile_name]
            return True
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            return False

    def clear(self) -> None:
        if self.state_path.exists():
            self.state_path.unlink(missing_ok=True)


class KeyboardEmulator:
    """Calculates natural typing cadence and dispatches character input."""

    def __init__(self, platform_driver=PlatformWindows):
        self.platform = platform_driver
        self.keywords = re.compile(
            r"\b(class|def|function|if|else|for|while|switch|case|return|import|try|catch|finally)\b"
        )
        self.block_delimiters = re.compile(r"[{}();]|\n\n+")

    @staticmethod
    def calculate_delay(config: TypingConfig) -> float:
        wpm = max(1, int(config.wpm))
        avg_char_delay = 60.0 / (wpm * 5.0)
        sigma = avg_char_delay * 0.1
        delay = random.gauss(avg_char_delay, sigma)
        return max(config.min_pause, min(config.max_pause, delay))

    @staticmethod
    def should_correct(config: TypingConfig) -> bool:
        return config.correction_chance > 0 and random.random() < config.correction_chance

    def should_pause(self, char: str, context: str) -> bool:
        if char in ".!?;:":
            return random.random() < 0.30
        if self.keywords.search(context[-20:]):
            return random.random() < 0.35
        if self.block_delimiters.search(context[-5:]):
            return random.random() < 0.25
        return False

    def type_character(self, char: str) -> None:
        self.platform.type_character(char)

    def simulate_correction(self, text: str, pos: int, config: TypingConfig) -> None:
        if pos <= 0:
            return
        num_chars = random.randint(1, min(3, pos))
        for _ in range(num_chars):
            self.type_character("\b")
            time.sleep(self.calculate_delay(config))
        for idx in range(pos - num_chars, pos):
            self.type_character(text[idx])
            time.sleep(self.calculate_delay(config))


class FileHandler:
    """Reads non-binary text files safely with encoding detection."""

    CHUNK_SIZE = 1024 * 1024

    @staticmethod
    def is_binary(file_path: str | Path) -> bool:
        try:
            with open(file_path, "rb") as handle:
                sample = handle.read(1024)
            return b"\0" in sample
        except OSError:
            return True

    @staticmethod
    def detect_encoding(file_path: str | Path) -> str:
        for encoding in ("utf-8", "utf-16", "cp1252", "iso-8859-1"):
            try:
                with open(file_path, "r", encoding=encoding) as handle:
                    handle.read(2048)
                return encoding
            except UnicodeDecodeError:
                continue
        raise ValueError("Unsupported or unreadable file encoding.")

    @classmethod
    def read_text_file(cls, file_path: str | Path) -> str:
        if cls.is_binary(file_path):
            raise ValueError("Binary files are not supported.")
        encoding = cls.detect_encoding(file_path)
        chunks: list[str] = []
        with open(file_path, "r", encoding=encoding) as handle:
            while True:
                chunk = handle.read(cls.CHUNK_SIZE)
                if not chunk:
                    break
                chunks.append(chunk)
        return "".join(chunks)


class AutoTyperCore:
    """Thread-safe controller for start, pause, resume, stop, and window-focus checks."""

    def __init__(self, state_path: str | Path = "autotyper_state.json"):
        self.state = AutoTyperState(state_path=state_path)
        self.emulator = KeyboardEmulator()
        self.typing_thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.pause_event.set()
        self.window_lock = False
        self.window_check_interval = 1.0
        self.last_window_check = 0.0
        self.status_queue: queue.Queue[tuple[str, str]] = queue.Queue()

    def start_typing(self, text: str, config: TypingConfig, start_delay: int = 3) -> None:
        if self.state.active:
            return
        self.state.active = True
        self.state.paused = False
        self.state.current_pos = 0
        self.state.total_chars = len(text)
        self.state.config = config
        self.stop_event.clear()
        self.pause_event.set()
        self.typing_thread = threading.Thread(
            target=self._typing_worker,
            args=(text, start_delay, 0),
            daemon=True,
        )
        self.typing_thread.start()

    def resume_typing(self, text: str, start_delay: int = 1) -> None:
        if self.state.active:
            return
        self.state.active = True
        self.state.paused = False
        self.state.total_chars = len(text)
        self.stop_event.clear()
        self.pause_event.set()
        self.typing_thread = threading.Thread(
            target=self._typing_worker,
            args=(text, start_delay, self.state.current_pos),
            daemon=True,
        )
        self.typing_thread.start()

    def stop_typing(self) -> None:
        self.state.active = False
        self.state.paused = False
        self.stop_event.set()
        self.pause_event.set()
        if self.typing_thread and self.typing_thread.is_alive():
            self.typing_thread.join(timeout=1.5)
        self.state.save()
        self.status_queue.put(("status", "Stopped"))

    def toggle_pause(self) -> None:
        if not self.state.active:
            return
        if self.state.paused:
            self.state.paused = False
            self.pause_event.set()
            self.status_queue.put(("status", "Typing..."))
        else:
            self.state.paused = True
            self.pause_event.clear()
            self.status_queue.put(("status", "Paused"))

    def _check_window_focus(self) -> bool:
        if not self.window_lock:
            return True
        now = time.time()
        if now - self.last_window_check < self.window_check_interval:
            return True
        self.last_window_check = now

        current_title, current_pid = PlatformWindows.get_foreground_window_info()
        if (
            current_title != self.state.window_title
            or (self.state.window_pid and current_pid != self.state.window_pid)
        ):
            self.state.paused = True
            self.pause_event.clear()
            self.status_queue.put(("status", "Paused: target window lost focus"))
            return False
        return True

    def _typing_worker(self, text: str, start_delay: int, start_pos: int) -> None:
        try:
            for remaining in range(start_delay, 0, -1):
                if self.stop_event.is_set():
                    self.status_queue.put(("done", "Stopped"))
                    return
                self.status_queue.put(("status", f"Starting in {remaining}s..."))
                time.sleep(1)

            self.status_queue.put(("status", "Typing..."))
            pos = max(0, min(start_pos, len(text)))
            while pos < len(text) and not self.stop_event.is_set():
                self.pause_event.wait()
                if self.stop_event.is_set():
                    break
                if not self._check_window_focus():
                    time.sleep(0.1)
                    continue

                char = text[pos]
                context = text[max(0, pos - 20) : pos]
                if pos > 0 and self.emulator.should_correct(self.state.config):
                    self.emulator.simulate_correction(text, pos, self.state.config)

                self.emulator.type_character(char)
                pos += 1
                self.state.current_pos = pos
                pct = int((pos / max(1, len(text))) * 100)
                self.status_queue.put(("progress", str(pct)))

                time.sleep(self.emulator.calculate_delay(self.state.config))
                if self.emulator.should_pause(char, context):
                    time.sleep(
                        random.uniform(
                            self.state.config.keyword_pause_min,
                            self.state.config.keyword_pause_max,
                        )
                    )

            if pos >= len(text) and not self.stop_event.is_set():
                self.state.active = False
                self.state.clear()
                self.status_queue.put(("progress", "100"))
                self.status_queue.put(("done", "Completed"))
            else:
                self.state.active = False
                self.status_queue.put(("done", "Stopped"))
        except Exception as exc:
            logger.exception("Typing worker error")
            self.state.active = False
            self.status_queue.put(("done", f"Error: {exc}"))


class AutoTyperGUI:
    """Tkinter desktop interface for controlled Windows text-entry automation."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("AutoTyper")
        self.root.geometry("560x620")
        self.root.minsize(520, 580)

        self.core = AutoTyperCore()
        self.text_content = ""
        self.file_path = ""
        self.profiles = self._load_profiles()

        self._create_widgets()
        self._load_previous_session()
        self._setup_hotkeys()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_status()

    def _load_profiles(self) -> dict:
        profiles_path = Path(__file__).resolve().with_name("profiles.json")
        if profiles_path.exists():
            try:
                return json.loads(profiles_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def _create_widgets(self) -> None:
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill="both", expand=True, padx=10, pady=8)

        main_tab = ttk.Frame(notebook)
        settings_tab = ttk.Frame(notebook)
        notebook.add(main_tab, text="Automate")
        notebook.add(settings_tab, text="Settings")

        # Main tab
        text_frame = ttk.LabelFrame(main_tab, text="Text Source (paste, open file, or drag-and-drop)")
        text_frame.pack(fill="both", expand=True, padx=8, pady=6)

        self.text_box = tk.Text(text_frame, height=10, wrap="word", font=("Consolas", 10))
        self.text_box.pack(fill="both", expand=True, padx=6, pady=6)
        if DND_FILES is not None and hasattr(self.text_box, "drop_target_register"):
            self.text_box.drop_target_register(DND_FILES)
            self.text_box.dnd_bind("<<Drop>>", self._on_drop)

        file_bar = ttk.Frame(text_frame)
        file_bar.pack(fill="x", padx=6, pady=(0, 6))
        ttk.Button(file_bar, text="Open File...", command=self.open_file).pack(side="left")
        ttk.Button(file_bar, text="Clear", command=self.clear_text).pack(side="left", padx=6)

        controls = ttk.Frame(main_tab)
        controls.pack(fill="x", padx=8, pady=4)

        self.start_btn = ttk.Button(controls, text="Start", command=self.start_typing)
        self.start_btn.pack(side="left", padx=3)

        self.resume_btn = ttk.Button(
            controls, text="Resume", command=self.resume_typing, state=tk.DISABLED
        )
        self.resume_btn.pack(side="left", padx=3)

        self.pause_btn = ttk.Button(
            controls, text="Pause / Resume", command=self.core.toggle_pause, state=tk.DISABLED
        )
        self.pause_btn.pack(side="left", padx=3)

        self.stop_btn = ttk.Button(
            controls, text="Stop", command=self.stop_typing, state=tk.DISABLED
        )
        self.stop_btn.pack(side="right", padx=3)

        opts = ttk.Frame(main_tab)
        opts.pack(fill="x", padx=8, pady=4)
        self.lock_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            opts,
            text="Pause if active target window changes",
            variable=self.lock_var,
        ).pack(anchor="w")

        self.realism_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            opts,
            text="Simulate occasional typo corrections",
            variable=self.realism_var,
        ).pack(anchor="w")

        speed_row = ttk.Frame(main_tab)
        speed_row.pack(fill="x", padx=8, pady=4)
        ttk.Label(speed_row, text="Speed (WPM):").pack(side="left")
        self.speed_var = tk.IntVar(value=80)
        self.speed_label = ttk.Label(speed_row, text="80 WPM", width=9)
        self.speed_label.pack(side="right")
        ttk.Scale(
            speed_row,
            from_=30,
            to=180,
            orient="horizontal",
            variable=self.speed_var,
            command=lambda val: self.speed_label.config(text=f"{int(float(val))} WPM"),
        ).pack(side="left", fill="x", expand=True, padx=8)

        self.progress_bar = ttk.Progressbar(main_tab, mode="determinate", maximum=100)
        self.progress_bar.pack(fill="x", padx=8, pady=(4, 2))

        # Settings tab
        profile_box = ttk.LabelFrame(settings_tab, text="Typing Profile")
        profile_box.pack(fill="x", padx=8, pady=8)
        self.profile_var = tk.StringVar(value=TypingProfile.FAST_CODER.name)
        for profile in (TypingProfile.FAST_CODER, TypingProfile.RELAXED_WRITER, TypingProfile.CUSTOM):
            ttk.Radiobutton(
                profile_box,
                text=profile.value,
                value=profile.name,
                variable=self.profile_var,
                command=lambda p=profile: self._apply_profile(p),
            ).pack(anchor="w", padx=8, pady=2)

        timing_box = ttk.LabelFrame(settings_tab, text="Timing & Delays")
        timing_box.pack(fill="x", padx=8, pady=8)
        ttk.Label(timing_box, text="Start Delay (seconds):").grid(row=0, column=0, sticky="w", padx=6, pady=4)
        self.delay_var = tk.IntVar(value=3)
        ttk.Spinbox(timing_box, from_=0, to=15, textvariable=self.delay_var, width=6).grid(
            row=0, column=1, sticky="w", padx=6, pady=4
        )

        ttk.Label(timing_box, text="Correction Chance (0.0 - 0.1):").grid(
            row=1, column=0, sticky="w", padx=6, pady=4
        )
        self.correction_var = tk.DoubleVar(value=0.02)
        ttk.Spinbox(
            timing_box, from_=0.0, to=0.1, increment=0.01, textvariable=self.correction_var, width=6
        ).grid(row=1, column=1, sticky="w", padx=6, pady=4)

        hotkey_box = ttk.LabelFrame(settings_tab, text="Global Hotkeys")
        hotkey_box.pack(fill="x", padx=8, pady=8)
        ttk.Label(
            hotkey_box,
            text="Ctrl+Shift+P: Pause / Resume\nCtrl+Shift+S: Stop and save position",
            justify="left",
        ).pack(anchor="w", padx=8, pady=6)

        # Status bar
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor="w").pack(
            side="bottom", fill="x"
        )

    def _apply_profile(self, profile: TypingProfile) -> None:
        self.core.state.config.apply_profile(profile)
        if profile.value in self.profiles:
            prof_data = self.profiles[profile.value]
            self.core.state.config.wpm = int(prof_data.get("wpm", self.core.state.config.wpm))
            self.core.state.config.correction_chance = float(
                prof_data.get("correction_chance", self.core.state.config.correction_chance)
            )
        self.speed_var.set(self.core.state.config.wpm)
        self.speed_label.config(text=f"{self.core.state.config.wpm} WPM")
        self.correction_var.set(self.core.state.config.correction_chance)

    def _setup_hotkeys(self) -> None:
        if sys.platform == "win32":
            try:
                PlatformWindows.register_hotkey(
                    "ctrl+shift+p", lambda: self.root.after(0, self.core.toggle_pause)
                )
                PlatformWindows.register_hotkey(
                    "ctrl+shift+s", lambda: self.root.after(0, self.stop_typing)
                )
            except Exception as exc:
                logger.warning("Global hotkey setup failed: %s", exc)

    def _load_previous_session(self) -> None:
        if self.core.state.load():
            self.resume_btn.config(state=tk.NORMAL)
            self.status_var.set("Previous session found (click Resume to continue).")

    def _on_drop(self, event) -> None:
        files = self.root.tk.splitlist(event.data)
        if files:
            self._load_file(files[0].strip("{}"))

    def open_file(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("Text & Code Files", "*.*")])
        if path:
            self._load_file(path)

    def _load_file(self, path: str) -> None:
        try:
            content = FileHandler.read_text_file(path)
            self.text_content = content
            self.file_path = path
            self.core.state.file_path = path
            preview = content[:2000] + ("\n\n... (truncated preview)" if len(content) > 2000 else "")
            self.text_box.delete("1.0", tk.END)
            self.text_box.insert(tk.END, preview)
            self.status_var.set(f"Loaded: {Path(path).name} ({len(content)} chars)")
        except Exception as exc:
            messagebox.showerror("File Error", str(exc))

    def clear_text(self) -> None:
        self.text_box.delete("1.0", tk.END)
        self.text_content = ""
        self.file_path = ""

    def _resolve_text(self) -> str:
        if self.text_content:
            return self.text_content
        return self.text_box.get("1.0", "end-1c")

    def _build_config(self) -> TypingConfig:
        cfg = TypingConfig()
        cfg.wpm = int(self.speed_var.get())
        cfg.correction_chance = float(self.correction_var.get()) if self.realism_var.get() else 0.0
        cfg.profile = TypingProfile[self.profile_var.get()]
        return cfg

    def start_typing(self) -> None:
        text = self._resolve_text()
        if not text:
            messagebox.showwarning("No Input", "Load a file or enter text before starting.")
            return

        title, pid = PlatformWindows.get_foreground_window_info()
        self.core.state.window_title = title
        self.core.state.window_pid = pid
        self.core.window_lock = self.lock_var.get()
        self.progress_bar.configure(value=0)

        self._set_running_buttons(True)
        self.core.start_typing(text, self._build_config(), start_delay=int(self.delay_var.get()))

    def resume_typing(self) -> None:
        text = self._resolve_text()
        if not text and self.core.state.file_path and os.path.exists(self.core.state.file_path):
            self._load_file(self.core.state.file_path)
            text = self.text_content
        if not text:
            messagebox.showwarning("No Input", "Load the text source to resume from saved position.")
            return

        title, pid = PlatformWindows.get_foreground_window_info()
        self.core.state.window_title = title
        self.core.state.window_pid = pid
        self.core.window_lock = self.lock_var.get()
        self._set_running_buttons(True)
        self.core.resume_typing(text, start_delay=1)

    def stop_typing(self) -> None:
        self.core.stop_typing()
        self._set_running_buttons(False)
        if self.core.state.current_pos < self.core.state.total_chars:
            self.resume_btn.config(state=tk.NORMAL)

    def _set_running_buttons(self, running: bool) -> None:
        self.start_btn.config(state=tk.DISABLED if running else tk.NORMAL)
        self.resume_btn.config(state=tk.DISABLED)
        self.pause_btn.config(state=tk.NORMAL if running else tk.DISABLED)
        self.stop_btn.config(state=tk.NORMAL if running else tk.DISABLED)

    def _poll_status(self) -> None:
        try:
            while not self.core.status_queue.empty():
                kind, value = self.core.status_queue.get_nowait()
                if kind == "status":
                    self.status_var.set(value)
                elif kind == "progress":
                    self.progress_bar.configure(value=int(value))
                elif kind == "done":
                    self.status_var.set(value)
                    self._set_running_buttons(False)
                    if self.core.state.current_pos < self.core.state.total_chars:
                        self.resume_btn.config(state=tk.NORMAL)
        except queue.Empty:
            pass
        self.root.after(150, self._poll_status)

    def _on_close(self) -> None:
        if self.core.state.active:
            self.core.stop_typing()
        PlatformWindows.clear_hotkeys()
        self.root.destroy()


def main() -> None:
    logging.basicConfig(
        filename="autotyper.log",
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )
    root = TkinterDnD.Tk() if TkinterDnD is not None else tk.Tk()
    AutoTyperGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
