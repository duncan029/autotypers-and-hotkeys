import os
import sys
import time
import random
import re
import threading
import json
import logging
import queue
from enum import Enum
from dataclasses import dataclass
from typing import List, Tuple, Optional, Callable
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinterdnd2 import DND_FILES, TkinterDnD

# Platform-specific imports
if sys.platform == 'win32':
    import win32gui
    import win32process
    import keyboard as kb_lib
    import win32con
    import win32api
elif sys.platform == 'darwin':
    # MacOS implementation would use Quartz
    pass
elif sys.platform == 'linux':
    # Linux implementation would use xdotool
    pass

# Set up logging
logging.basicConfig(
    filename='autotyper.log',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

class TypingProfile(Enum):
    FAST_CODER = 1
    RELAXED_WRITER = 2
    CUSTOM = 3

@dataclass
class TypingConfig:
    wpm: int = 80
    correction_chance: float = 0.02
    min_pause: float = 0.05
    max_pause: float = 0.2
    keyword_pause_min: float = 0.5
    keyword_pause_max: float = 2.0
    block_pause_min: float = 0.3
    block_pause_max: float = 1.5
    profile: TypingProfile = TypingProfile.FAST_CODER

    def apply_profile(self, profile: TypingProfile):
        self.profile = profile
        if profile == TypingProfile.FAST_CODER:
            self.wpm = 70
            self.correction_chance = 0.02
            self.min_pause = 0.04
            self.max_pause = 0.15
        elif profile == TypingProfile.RELAXED_WRITER:
            self.wpm = 50
            self.correction_chance = 0.05
            self.min_pause = 0.1
            self.max_pause = 0.3

class AutoTyperState:
    def __init__(self):
        self.current_pos = 0
        self.total_chars = 0
        self.start_time = 0
        self.window_title = ""
        self.window_pid = 0
        self.file_path = ""
        self.config = TypingConfig()
        self.active = False
        self.paused = False

    def save(self, file_path="autotyper_state.json"):
        state = {
            "current_pos": self.current_pos,
            "total_chars": self.total_chars,
            "window_title": self.window_title,
            "window_pid": self.window_pid,
            "file_path": self.file_path,
            "config": {
                "wpm": self.config.wpm,
                "correction_chance": self.config.correction_chance,
                "profile": self.config.profile.name
            }
        }
        with open(file_path, 'w') as f:
            json.dump(state, f)

    def load(self, file_path="autotyper_state.json"):
        try:
            with open(file_path, 'r') as f:
                state = json.load(f)
            self.current_pos = state["current_pos"]
            self.total_chars = state["total_chars"]
            self.window_title = state["window_title"]
            self.window_pid = state["window_pid"]
            self.file_path = state["file_path"]
            config = state["config"]
            self.config.wpm = config["wpm"]
            self.config.correction_chance = config["correction_chance"]
            self.config.profile = TypingProfile[config["profile"]]
            return True
        except (FileNotFoundError, json.JSONDecodeError, KeyError):
            return False

class KeyboardEmulator:
    def __init__(self, platform: str):
        self.platform = platform
        self.keywords = re.compile(
            r'\b(class|def|function|if|else|for|while|switch|case|return|import|package|struct|interface|try|catch|finally)\b'
        )
        self.block_delimiters = re.compile(r'[{}();]|\n\n+')
        self.combining_chars = re.compile(r'[\u0300-\u036F\u1AB0-\u1AFF\u1DC0-\u1DFF\u20D0-\u20FF\uFE20-\uFE2F]')
    
    def calculate_delay(self, config: TypingConfig) -> float:
        """Calculate delay with Gaussian distribution based on typing speed"""
        avg_char_delay = 60.0 / (config.wpm * 5)  # 5 chars per word
        sigma = avg_char_delay * 0.1  # 10% variability
        return max(config.min_pause, min(config.max_pause, random.gauss(avg_char_delay, sigma)))
    
    def should_correct(self, config: TypingConfig) -> bool:
        """Determine if we should simulate a typing correction"""
        return random.random() < config.correction_chance
    
    def should_pause(self, config: TypingConfig, char: str, context: str) -> bool:
        """Determine if we should pause for 'thinking'"""
        if char in '.!?;:':
            return random.random() < 0.3  # 30% chance after punctuation
        
        # Check for keywords in the recent context
        if self.keywords.search(context[-20:]):
            return random.random() < 0.4  # 40% chance after keywords
        
        # Check for block delimiters
        if self.block_delimiters.search(context[-5:]):
            return random.random() < 0.25  # 25% chance after blocks
        
        return False
    
    def type_character(self, char: str):
        """Platform-specific character typing"""
        if sys.platform == 'win32':
            # Handle special keys
            if char == '\n':
                kb_lib.press_and_release('enter')
            elif char == '\t':
                kb_lib.press_and_release('tab')
            elif char == '\b':
                kb_lib.press_and_release('backspace')
            else:
                kb_lib.write(char, delay=0)
        # Other platforms would have their own implementations
    
    def simulate_correction(self, text: str, pos: int, config: TypingConfig):
        """Simulate a human-like correction sequence"""
        # How many characters to correct (1-3)
        num_chars = random.randint(1, min(3, pos))
        
        # Backspace the characters
        for _ in range(num_chars):
            self.type_character('\b')
            time.sleep(self.calculate_delay(config))
        
        # Retype the characters correctly
        for i in range(pos - num_chars, pos):
            self.type_character(text[i])
            time.sleep(self.calculate_delay(config))

class FileHandler:
    CHUNK_SIZE = 1024 * 1024  # 1MB chunks
    
    @staticmethod
    def detect_encoding(file_path: str) -> str:
        """Detect file encoding"""
        try:
            # Try common encodings
            for encoding in ['utf-8', 'utf-16', 'iso-8859-1', 'cp1252']:
                try:
                    with open(file_path, 'r', encoding=encoding) as f:
                        f.read(1024)  # Read a small sample
                    return encoding
                except UnicodeDecodeError:
                    continue
            return 'unknown'
        except Exception as e:
            logging.error(f"Encoding detection failed: {e}")
            return 'unknown'
    
    @staticmethod
    def is_binary(file_path: str) -> bool:
        """Check if a file is binary"""
        try:
            with open(file_path, 'rb') as f:
                chunk = f.read(1024)
                if b'\0' in chunk:  # Null bytes indicate binary
                    return True
                
                # Check for non-UTF-8 characters
                try:
                    chunk.decode('utf-8')
                except UnicodeDecodeError:
                    return True
            return False
        except Exception as e:
            logging.error(f"Binary check failed: {e}")
            return True
    
    @staticmethod
    def read_file(file_path: str) -> List[str]:
        """Read file in chunks with proper encoding handling"""
        if FileHandler.is_binary(file_path):
            raise ValueError("Binary files are not supported")
        
        encoding = FileHandler.detect_encoding(file_path)
        if encoding == 'unknown':
            raise ValueError("Unsupported file encoding")
        
        chunks = []
        try:
            with open(file_path, 'r', encoding=encoding) as f:
                while True:
                    chunk = f.read(FileHandler.CHUNK_SIZE)
                    if not chunk:
                        break
                    chunks.append(chunk)
            return chunks
        except Exception as e:
            logging.error(f"File read error: {e}")
            raise

class AutoTyperCore:
    def __init__(self):
        self.state = AutoTyperState()
        self.emulator = KeyboardEmulator(sys.platform)
        self.typing_thread = None
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.pause_event.set()  # Start in unpaused state
        self.window_lock = False
        self.window_check_interval = 2.0
        self.last_window_check = 0
        self.status_queue = queue.Queue()
    
    def start_typing(self, text: str, config: TypingConfig, start_delay: int = 3):
        """Start the typing process"""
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
            args=(text, start_delay),
            daemon=True
        )
        self.typing_thread.start()
    
    def resume_typing(self, text: str, start_delay: int = 1):
        """Resume typing from saved position"""
        if self.state.active:
            return
        
        self.state.active = True
        self.state.paused = False
        self.stop_event.clear()
        self.pause_event.set()
        
        self.typing_thread = threading.Thread(
            target=self._typing_worker,
            args=(text, start_delay, self.state.current_pos),
            daemon=True
        )
        self.typing_thread.start()
    
    def stop_typing(self):
        """Stop the typing process"""
        self.state.active = False
        self.state.paused = False
        self.stop_event.set()
        self.pause_event.set()  # Unpause if paused
        
        if self.typing_thread and self.typing_thread.is_alive():
            self.typing_thread.join(timeout=1.0)
        
        self.state.save()
    
    def pause_typing(self):
        """Pause the typing process"""
        if not self.state.active:
            return
        
        self.state.paused = True
        self.pause_event.clear()
        self.status_queue.put("Paused")
    
    def unpause_typing(self):
        """Unpause the typing process"""
        if not self.state.active or not self.state.paused:
            return
        
        self.state.paused = False
        self.pause_event.set()
        self.status_queue.put("Typing...")
    
    def toggle_pause(self):
        """Toggle pause state"""
        if self.state.paused:
            self.unpause_typing()
        else:
            self.pause_typing()
    
    def _check_window_focus(self):
        """Verify if the target window is still focused"""
        if not self.window_lock:
            return True
        
        if time.time() - self.last_window_check < self.window_check_interval:
            return True
        
        self.last_window_check = time.time()
        
        if sys.platform == 'win32':
            try:
                current_window = win32gui.GetForegroundWindow()
                current_title = win32gui.GetWindowText(current_window)
                current_pid = win32process.GetWindowThreadProcessId(current_window)[1]
                
                if (current_title != self.state.window_title or 
                    current_pid != self.state.window_pid):
                    self.status_queue.put("Target window changed, please reselect")
                    self.pause_typing()
                    return False
            except Exception as e:
                logging.error(f"Window check failed: {e}")
        
        return True
    
    def _typing_worker(self, text: str, start_delay: int, start_pos: int = 0):
        """Worker thread that handles the typing process"""
        try:
            # Initial delay
            time.sleep(start_delay)
            
            pos = start_pos
            last_context = ""
            
            while pos < len(text) and not self.stop_event.is_set():
                # Check for pause
                self.pause_event.wait()
                
                # Check window focus
                if not self._check_window_focus():
                    time.sleep(0.1)
                    continue
                
                # Get current character and context
                char = text[pos]
                context = text[max(0, pos-20):pos]
                
                # Simulate corrections
                if self.emulator.should_correct(self.state.config):
                    self.emulator.simulate_correction(text, pos, self.state.config)
                
                # Type the character
                self.emulator.type_character(char)
                
                # Update state
                pos += 1
                self.state.current_pos = pos
                last_context += char
                
                # Add delays
                time.sleep(self.emulator.calculate_delay(self.state.config))
                
                # Add thinking pauses
                if self.emulator.should_pause(self.state.config, char, context):
                    pause_time = random.uniform(
                        self.state.config.keyword_pause_min,
                        self.state.config.keyword_pause_max
                    )
                    time.sleep(pause_time)
            
            # Clean up after completion
            if pos >= len(text):
                self.state.active = False
                self.status_queue.put("Completed")
                # Delete state file on successful completion
                try:
                    os.remove("autotyper_state.json")
                except FileNotFoundError:
                    pass
            else:
                self.status_queue.put("Stopped")
        
        except Exception as e:
            logging.exception("Typing worker crashed")
            self.status_queue.put(f"Error: {str(e)}")
            self.state.active = False

class AutoTyperGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Advanced AutoTyper")
        self.root.geometry("400x300")
        self.root.resizable(False, False)
        self.root.configure(bg="#F5F5F5")
        
        # Center the window
        self._center_window()
        
        # Initialize core
        self.core = AutoTyperCore()
        self.text_content = ""
        self.file_path = ""
        self.dark_mode = False
        
        # Create UI
        self._create_gui()
        
        # Load previous state if available
        self._check_previous_session()
        
        # Set up hotkeys
        self._setup_hotkeys()
        
        # Start status monitor
        self._monitor_status()
    
    def _center_window(self):
        """Center the window on screen"""
        self.root.update_idletasks()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() // 2) - (width // 2)
        y = (self.root.winfo_screenheight() // 2) - (height // 2)
        self.root.geometry(f'+{x}+{y}')
    
    def _create_gui(self):
        """Create the GUI components"""
        # Create notebook (tabs)
        self.notebook = ttk.Notebook(self.root)
        self.file_tab = ttk.Frame(self.notebook)
        self.settings_tab = ttk.Frame(self.notebook)
        self.about_tab = ttk.Frame(self.notebook)
        
        self.notebook.add(self.file_tab, text="Type")
        self.notebook.add(self.settings_tab, text="Settings")
        self.notebook.add(self.about_tab, text="About")
        self.notebook.pack(fill="both", expand=True, padx=10, pady=5)
        
        # File Tab
        self._create_file_tab()
        
        # Settings Tab
        self._create_settings_tab()
        
        # About Tab
        self._create_about_tab()
        
        # Status bar
        self.status_var = tk.StringVar(value="Ready")
        self.status_bar = tk.Label(
            self.root, textvariable=self.status_var,
            bd=1, relief=tk.SUNKEN, anchor=tk.W,
            bg="#F5F5F5", fg="#333333"
        )
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)
    
    def _create_file_tab(self):
        """Create the file typing tab"""
        # Text input area
        text_frame = ttk.LabelFrame(self.file_tab, text="Text to Type")
        text_frame.pack(fill="both", expand=True, padx=10, pady=5)
        
        self.text_box = tk.Text(
            text_frame, height=8, wrap="word",
            font=("Consolas", 10)
        )
        self.text_box.pack(fill="both", expand=True, padx=5, pady=5)
        
        # File controls
        file_controls = tk.Frame(text_frame)
        file_controls.pack(fill="x", padx=5, pady=5)
        
        self.open_btn = tk.Button(
            file_controls, text="Open File",
            command=self.open_file, width=10
        )
        self.open_btn.pack(side=tk.LEFT)
        
        self.clear_btn = tk.Button(
            file_controls, text="Clear",
            command=self.clear_text, width=10
        )
        self.clear_btn.pack(side=tk.LEFT, padx=5)
        
        # Control buttons
        btn_frame = tk.Frame(self.file_tab)
        btn_frame.pack(fill="x", padx=10, pady=5)
        
        self.start_btn = tk.Button(
            btn_frame, text="Start", bg="#4CAF50", fg="white",
            font=("Arial", 10, "bold"), width=10,
            command=self.start_typing
        )
        self.start_btn.pack(side=tk.LEFT, padx=2)
        
        self.resume_btn = tk.Button(
            btn_frame, text="Resume", bg="#2196F3", fg="white",
            font=("Arial", 10, "bold"), width=10,
            command=self.resume_typing, state=tk.DISABLED
        )
        self.resume_btn.pack(side=tk.LEFT, padx=2)
        
        self.stop_btn = tk.Button(
            btn_frame, text="Stop", bg="#F44336", fg="white",
            font=("Arial", 10, "bold"), width=10,
            command=self.stop_typing, state=tk.DISABLED
        )
        self.stop_btn.pack(side=tk.RIGHT, padx=2)
        
        # Options
        options_frame = tk.Frame(self.file_tab)
        options_frame.pack(fill="x", padx=10, pady=5)
        
        self.autoselect_var = tk.BooleanVar(value=False)
        self.autoselect_cb = tk.Checkbutton(
            options_frame, text="Autoselect target window",
            variable=self.autoselect_var,
            bg="#F5F5F5", fg="#333333"
        )
        self.autoselect_cb.pack(anchor="w")
        
        self.realism_var = tk.BooleanVar(value=True)
        self.realism_cb = tk.Checkbutton(
            options_frame, text="Maximize typing realism",
            variable=self.realism_var,
            bg="#F5F5F5", fg="#333333"
        )
        self.realism_cb.pack(anchor="w")
        
        self.lock_var = tk.BooleanVar(value=False)
        self.lock_cb = tk.Checkbutton(
            options_frame, text="Lock to window",
            variable=self.lock_var,
            bg="#F5F5F5", fg="#333333"
        )
        self.lock_cb.pack(anchor="w")
        
        # Speed control
        speed_frame = tk.Frame(self.file_tab)
        speed_frame.pack(fill="x", padx=10, pady=5)
        
        tk.Label(
            speed_frame, text="Typing Speed (WPM):",
            bg="#F5F5F5", fg="#333333"
        ).pack(side=tk.LEFT)
        
        self.speed_var = tk.IntVar(value=80)
        self.speed_scale = tk.Scale(
            speed_frame, from_=40, to=120,
            orient=tk.HORIZONTAL, length=150,
            variable=self.speed_var, showvalue=True,
            bg="#F5F5F5", fg="#333333"
        )
        self.speed_scale.pack(side=tk.RIGHT)
    
    def _create_settings_tab(self):
        """Create the settings tab"""
        # Typing profiles
        profile_frame = ttk.LabelFrame(self.settings_tab, text="Typing Profiles")
        profile_frame.pack(fill="x", padx=10, pady=5)
        
        self.profile_var = tk.StringVar(value="Fast Coder")
        
        profiles = [
            ("Fast Coder", TypingProfile.FAST_CODER),
            ("Relaxed Writer", TypingProfile.RELAXED_WRITER),
            ("Custom", TypingProfile.CUSTOM)
        ]
        
        for text, profile in profiles:
            rb = tk.Radiobutton(
                profile_frame, text=text, variable=self.profile_var,
                value=text, command=lambda p=profile: self._apply_profile(p),
                bg="#F5F5F5", fg="#333333"
            )
            rb.pack(anchor="w", padx=5, pady=2)
        
        # Correction settings
        correction_frame = ttk.LabelFrame(self.settings_tab, text="Correction Settings")
        correction_frame.pack(fill="x", padx=10, pady=5)
        
        tk.Label(
            correction_frame, text="Correction Chance:",
            bg="#F5F5F5", fg="#333333"
        ).pack(anchor="w", padx=5)
        
        self.correction_var = tk.DoubleVar(value=0.02)
        correction_scale = tk.Scale(
            correction_frame, from_=0, to=0.1,
            resolution=0.01, orient=tk.HORIZONTAL,
            variable=self.correction_var,
            bg="#F5F5F5", fg="#333333"
        )
        correction_scale.pack(fill="x", padx=5, pady=5)
        
        # Pause settings
        pause_frame = ttk.LabelFrame(self.settings_tab, text="Pause Settings")
        pause_frame.pack(fill="x", padx=10, pady=5)
        
        tk.Label(
            pause_frame, text="Keyword Pause Min:",
            bg="#F5F5F5", fg="#333333"
        ).grid(row=0, column=0, padx=5, pady=2, sticky="w")
        
        self.kp_min_var = tk.DoubleVar(value=0.5)
        tk.Spinbox(
            pause_frame, from_=0.1, to=2.0, increment=0.1,
            textvariable=self.kp_min_var, width=5
        ).grid(row=0, column=1, padx=5, pady=2)
        
        tk.Label(
            pause_frame, text="Keyword Pause Max:",
            bg="#F5F5F5", fg="#333333"
        ).grid(row=1, column=0, padx=5, pady=2, sticky="w")
        
        self.kp_max_var = tk.DoubleVar(value=2.0)
        tk.Spinbox(
            pause_frame, from_=0.1, to=5.0, increment=0.1,
            textvariable=self.kp_max_var, width=5
        ).grid(row=1, column=1, padx=5, pady=2)
        
        # Theme toggle
        theme_frame = tk.Frame(self.settings_tab)
        theme_frame.pack(fill="x", padx=10, pady=10)
        
        self.theme_btn = tk.Button(
            theme_frame, text="Switch to Dark Mode",
            command=self.toggle_theme, width=15
        )
        self.theme_btn.pack(side=tk.RIGHT)
    
    def _create_about_tab(self):
        """Create the about tab"""
        about_frame = tk.Frame(self.about_tab, bg="#F5F5F5")
        about_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Logo placeholder
        logo_label = tk.Label(
            about_frame, text="Advanced AutoTyper",
            font=("Arial", 16, "bold"), bg="#F5F5F5", fg="#333333"
        )
        logo_label.pack(pady=10)
        
        version_label = tk.Label(
            about_frame, text="Version 1.0",
            font=("Arial", 12), bg="#F5F5F5", fg="#666666"
        )
        version_label.pack(pady=5)
        
        desc_label = tk.Label(
            about_frame,
            text="A professional tool to simulate human typing behavior\nfor code, text, and structured data files.",
            font=("Arial", 10), bg="#F5F5F5", fg="#333333",
            justify="center"
        )
        desc_label.pack(pady=10)
        
        copyright_label = tk.Label(
            about_frame, text="© 2023 Advanced AutoTyper",
            font=("Arial", 9), bg="#F5F5F5", fg="#666666"
        )
        copyright_label.pack(side=tk.BOTTOM, pady=10)
    
    def _apply_profile(self, profile: TypingProfile):
        """Apply a typing profile"""
        self.core.state.config.apply_profile(profile)
        self.speed_var.set(self.core.state.config.wpm)
        self.correction_var.set(self.core.state.config.correction_chance)
        self.kp_min_var.set(self.core.state.config.keyword_pause_min)
        self.kp_max_var.set(self.core.state.config.keyword_pause_max)
    
    def _check_previous_session(self):
        """Check for previous session state"""
        if self.core.state.load():
            self.resume_btn.config(state=tk.NORMAL)
    
    def _setup_hotkeys(self):
        """Set up global hotkeys"""
        if sys.platform == 'win32':
            kb_lib.add_hotkey('p', self.toggle_pause)
            kb_lib.add_hotkey('ctrl+shift+p', self.toggle_pause)
            kb_lib.add_hotkey('ctrl+shift+s', self.stop_typing)
    
    def _monitor_status(self):
        """Monitor status from the core"""
        try:
            while not self.core.status_queue.empty():
                status = self.core.status_queue.get_nowait()
                self.status_var.set(status)
        except queue.Empty:
            pass
        
        self.root.after(500, self._monitor_status)
    
    def toggle_theme(self):
        """Toggle between light and dark themes"""
        self.dark_mode = not self.dark_mode
        
        if self.dark_mode:
            self.root.configure(bg="#333333")
            self.status_bar.configure(bg="#333333", fg="#FFFFFF")
            self.text_box.configure(bg="#222222", fg="#FFFFFF")
            self.theme_btn.config(text="Switch to Light Mode")
        else:
            self.root.configure(bg="#F5F5F5")
            self.status_bar.configure(bg="#F5F5F5", fg="#333333")
            self.text_box.configure(bg="#FFFFFF", fg="#000000")
            self.theme_btn.config(text="Switch to Dark Mode")
    
    def open_file(self):
        """Open a file for typing"""
        file_path = filedialog.askopenfilename(
            filetypes=[
                ("All Supported Files", 
                 "*.txt *.py *.c *.cpp *.h *.java *.cs *.js *.ts *.html *.css "
                 "*.json *.xml *.yml *.yaml *.md *.csv *.ini"),
                ("Text Files", "*.txt"),
                ("Code Files", "*.py *.c *.cpp *.h *.java *.cs *.js *.ts"),
                ("Data Files", "*.json *.xml *.yml *.yaml *.csv"),
                ("Config Files", "*.ini"),
                ("All Files", "*.*")
            ]
        )
        
        if not file_path:
            return
        
        try:
            # Check if binary
            if FileHandler.is_binary(file_path):
                messagebox.showerror("Error", "Binary files are not supported")
                return
            
            # Read file
            chunks = FileHandler.read_file(file_path)
            self.text_content = "".join(chunks)
            
            # Display first 1000 characters
            display_text = self.text_content[:1000]
            if len(self.text_content) > 1000:
                display_text += "\n\n... (file too large, only first 1000 characters shown)"
            
            self.text_box.delete(1.0, tk.END)
            self.text_box.insert(tk.END, display_text)
            self.file_path = file_path
            self.core.state.file_path = file_path
            self.status_var.set(f"Loaded: {os.path.basename(file_path)}")
        except Exception as e:
            messagebox.showerror("File Error", f"Failed to load file:\n{str(e)}")
    
    def clear_text(self):
        """Clear the text box"""
        self.text_box.delete(1.0, tk.END)
        self.text_content = ""
        self.file_path = ""
    
    def toggle_pause(self):
        """Toggle pause state"""
        self.core.toggle_pause()
        if self.core.state.paused:
            self.status_var.set("Paused")
        else:
            self.status_var.set("Typing...")
    
    def start_typing(self):
        """Start typing process"""
        # Get text from text box if no file is loaded
        if not self.text_content:
            self.text_content = self.text_box.get("1.0", tk.END).strip()
            if not self.text_content:
                messagebox.showwarning("Input Error", "No text to type!")
                return
        
        # Get target window info
        if self.autoselect_var.get() and sys.platform == 'win32':
            try:
                hwnd = win32gui.GetForegroundWindow()
                self.core.state.window_title = win32gui.GetWindowText(hwnd)
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                self.core.state.window_pid = pid
            except Exception as e:
                logging.error(f"Window selection failed: {e}")
        
        # Configure typing
        config = TypingConfig()
        config.wpm = self.speed_var.get()
        config.correction_chance = self.correction_var.get()
        config.keyword_pause_min = self.kp_min_var.get()
        config.keyword_pause_max = self.kp_max_var.get()
        
        if self.realism_var.get():
            config.correction_chance = max(config.correction_chance, 0.05)
        
        self.core.state.config = config
        self.core.window_lock = self.lock_var.get()
        
        # Start typing
        start_delay = 3  # seconds
        self.core.start_typing(self.text_content, config, start_delay)
        
        # Update UI
        self.start_btn.config(state=tk.DISABLED)
        self.resume_btn.config(state=tk.DISABLED)
        self.stop_btn.config(state=tk.NORMAL)
        self.status_var.set(f"Starting in {start_delay} seconds...")
    
    def resume_typing(self):
        """Resume from previous state"""
        # Get text from text box if no file is loaded
        if not self.text_content:
            self.text_content = self.text_box.get("1.0", tk.END).strip()
            if not self.text_content:
                messagebox.showwarning("Input Error", "No text to type!")
                return
        
        # Resume typing
        start_delay = 1  # second
        self.core.resume_typing(self.text_content, start_delay)
        
        # Update UI
        self.start_btn.config(state=tk.DISABLED)
        self.resume_btn.config(state=tk.DISABLED)
        self.stop_btn.config(state=tk.NORMAL)
        self.status_var.set("Resuming...")
    
    def stop_typing(self):
        """Stop typing process"""
        self.core.stop_typing()
        
        # Update UI
        self.start_btn.config(state=tk.NORMAL)
        self.stop_btn.config(state=tk.DISABLED)
        
        if self.core.state.current_pos < len(self.text_content):
            self.resume_btn.config(state=tk.NORMAL)
        else:
            self.resume_btn.config(state=tk.DISABLED)
        
        self.status_var.set("Stopped")

def main():
    root = TkinterDnD.Tk()
    app = AutoTyperGUI(root)
    root.mainloop()

if __name__ == "__main__":
    main()