import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinterdnd2 import DND_FILES, TkinterDnD
import threading
import time
import os
import random
import re
import json
from typing import List, Optional
import win32gui
import win32con
import keyboard
import chardet
import ctypes
import numpy as np

class PlatformWindows:
    def __init__(self):
        self.log_file = "autotyper.log"

    def get_window_title(self) -> Optional[str]:
        try:
            hwnd = win32gui.GetForegroundWindow()
            return win32gui.GetWindowText(hwnd)
        except Exception as e:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(f"Error getting window title: {e}\n")
            return None

    def type_character(self, char: str):
        try:
            keyboard.write(char)
        except Exception as e:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(f"Error typing character '{char}': {e}\n")

    def get_window_position(self, hwnd: int) -> Optional[tuple]:
        try:
            rect = win32gui.GetWindowRect(hwnd)
            return (rect[0], rect[1], rect[2], rect[3])
        except Exception as e:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(f"Error getting window position: {e}\n")
            return None

    def get_window_at_cursor(self) -> Optional[int]:
        try:
            x, y = win32gui.GetCursorPos()
            hwnd = win32gui.WindowFromPoint((x, y))
            if hwnd:
                return hwnd
            return None
        except Exception as e:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(f"Error getting window at cursor: {e}\n")
            return None

    def get_screen_bounds(self) -> tuple:
        try:
            return (0, 0, ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1))
        except Exception as e:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(f"Error getting screen bounds: {e}\n")
            return (0, 0, 1920, 1080)

class AutoTyperGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Advanced AutoTyper - Version 1.0")
        self.root.geometry("600x600")
        self.root.resizable(False, False)
        self.root.configure(bg="#F5F5F5")
        self.root.eval('tk::PlaceWindow . center')
        self.root.wm_attributes("-alpha", 1.0)
        self.root.wm_attributes("-topmost", False)

        self.is_typing = False
        self.is_paused = False
        self.current_pos = 0
        self.total_chars = 0
        self.text_to_type: List[str] = []
        self.target_window_title = None
        self.saved_pos_file = "autotyper_state.txt"
        self.keywords = re.compile(r'\b(class|def|for|while|if|else|return|function|switch|case|try|catch|finally|import|from|package|struct|interface)\b')
        self.pause_event = threading.Event()
        self.platform = PlatformWindows()
        self.chunk_size = 1024 * 1024
        self.file_path = None

        self.pinned_hwnd = None
        self.is_pinned = False
        self.pin_thread = None
        self.stop_pin_thread = False
        self.is_idle = False

        self.profiles = {
            "Fast Coder": {"wpm": 80, "correction_chance": 0.02, "pause_duration": (0.1, 0.5)},
            "Relaxed Writer": {"wpm": 60, "correction_chance": 0.05, "pause_duration": (0.5, 2.0)}
        }
        self.current_profile = "Fast Coder"

        # Advanced typing behavior parameters
        self.typing_behavior = {
            "word_delay": 0.1,          # Extra delay after words
            "sentence_delay": 0.3,       # Extra delay after sentences
            "paragraph_delay": 0.8,      # Extra delay after paragraphs
            "block_delay": 0.5,          # Extra delay after code blocks
            "error_rate": 0.03,          # Base error rate
            "correction_delay": 0.15,    # Delay during corrections
            "thinking_time": 0.7,        # Thinking time before complex constructs
            "speed_variation": 0.2,      # Speed variation factor
            "key_accuracy": 0.97,        # Key accuracy percentage
            "pause_frequency": 0.05,     # Chance of random pause
            "pause_duration": (0.1, 0.4) # Random pause duration range
        }

        self.setup_gui()
        self.load_profiles()
        if self.load_position():
            if messagebox.askyesno("Resume", "Previous session found, resume?"):
                self.resume_typing()
        self.root.bind("<u>", self.toggle_pin_hotkey)  # Bind 'U' key to toggle pinning
        self.root.bind("<U>", self.toggle_pin_hotkey)  # Also bind uppercase 'U' for consistency

    def setup_gui(self):
        self.root.configure(bg="#F5F5F5")
        self.notebook = ttk.Notebook(self.root)
        self.file_tab = ttk.Frame(self.notebook)
        self.about_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.file_tab, text="File")
        self.notebook.add(self.about_tab, text="About")
        self.notebook.pack(pady=5, fill="both", expand=True)

        self.text_label = tk.Label(self.file_tab, text="TEXT BELOW: (paste text, open file text, save text in file)", bg="#F5F5F5", fg="#333333", font=("Arial", 12))
        self.text_label.grid(row=0, column=0, sticky="w", padx=10)

        self.text_frame = tk.Frame(self.file_tab, bg="#F5F5F5")
        self.text_frame.grid(row=1, column=0, padx=10, pady=5, sticky="nsew")
        self.text_box = tk.Text(self.text_frame, height=5, width=50, bd=1, relief="solid", font=("Arial", 12))
        self.text_box.pack(side="left", fill="both", expand=True)
        text_scroll = tk.Scrollbar(self.text_frame, command=self.text_box.yview)
        text_scroll.pack(side="right", fill="y")
        self.text_box.config(yscrollcommand=text_scroll.set)
        self.text_box.drop_target_register(DND_FILES)
        self.text_box.dnd_bind('<<Drop>>', self.handle_drop)

        self.open_button = tk.Button(self.file_tab, text="Open File", command=self.open_file, bg="#F5F5F5", fg="#333333", font=("Arial", 10))
        self.open_button.grid(row=2, column=0, sticky="w", padx=10)

        self.button_frame = tk.Frame(self.file_tab, bg="#F5F5F5")
        self.button_frame.grid(row=3, column=0, sticky="ew", padx=10, pady=5)
        self.start_button = tk.Button(self.button_frame, text="START", bg="#00FF00", fg="white", font=("Arial", 12, "bold"), width=9, command=self.start_typing)
        self.start_button.pack(side="left", padx=2)
        self.resume_button = tk.Button(self.button_frame, text="Resume", bg="#0066FF", fg="white", font=("Arial", 12, "bold"), width=9, command=self.resume_typing)
        self.resume_button.pack(side="left", padx=2)
        self.stop_button = tk.Button(self.button_frame, text="STOP", bg="#FF0000", fg="white", font=("Arial", 12, "bold"), width=9, command=self.stop_typing, state="disabled")
        self.stop_button.pack(side="right", padx=2)

        self.autoselect_var = tk.BooleanVar(value=True)
        self.autoselect_check = tk.Checkbutton(self.file_tab, text="Autoselect open editor", variable=self.autoselect_var, bg="#F5F5F5", fg="#333333", font=("Arial", 12))
        self.autoselect_check.grid(row=4, column=0, sticky="w", padx=10, pady=2)
        
        self.max_realism_var = tk.BooleanVar()
        self.max_realism_check = tk.Checkbutton(self.file_tab, text="Maximum type power", variable=self.max_realism_var, bg="#F5F5F5", fg="#333333", font=("Arial", 12))
        self.max_realism_check.grid(row=5, column=0, sticky="w", padx=10, pady=2)

        self.lock_window_var = tk.BooleanVar()
        self.lock_window_check = tk.Checkbutton(self.file_tab, text="Lock to window", variable=self.lock_window_var, bg="#F5F5F5", fg="#333333", font=("Arial", 12))
        self.lock_window_check.grid(row=6, column=0, sticky="w", padx=10, pady=2)

        self.idle_mode_var = tk.BooleanVar()
        self.idle_mode_check = tk.Checkbutton(self.file_tab, text="Idle Mode", variable=self.idle_mode_var, command=self.toggle_idle_mode, bg="#F5F5F5", fg="#333333", font=("Arial", 12))
        self.idle_mode_check.grid(row=7, column=0, sticky="w", padx=10, pady=2)

        self.loops_frame = tk.Frame(self.file_tab, bg="#F5F5F5")
        self.loops_frame.grid(row=8, column=0, sticky="ew", padx=10, pady=2)
        self.loops_label = tk.Label(self.loops_frame, text="No. of Laps", bg="#F5F5F5", fg="#333333", font=("Arial", 12))
        self.loops_label.pack(side="left")
        self.loops_spinbox = tk.Spinbox(self.loops_frame, from_=1, to=10, width=5, font=("Arial", 12))
        self.loops_spinbox.delete(0, "end")
        self.loops_spinbox.insert(0, "1")
        self.loops_spinbox.pack(side="right")

        self.delay_frame = tk.Frame(self.file_tab, bg="#F5F5F5")
        self.delay_frame.grid(row=9, column=0, sticky="ew", padx=10, pady=2)
        self.delay_label = tk.Label(self.delay_frame, text="Seconds left to start", bg="#F5F5F5", fg="#333333", font=("Arial", 12))
        self.delay_label.pack(side="left")
        self.delay_spinbox = tk.Spinbox(self.delay_frame, from_=0, to=10, width=5, font=("Arial", 12))
        self.delay_spinbox.delete(0, "end")
        self.delay_spinbox.insert(0, "3")
        self.delay_spinbox.pack(side="right")

        self.speed_label = tk.Label(self.file_tab, text="Adjust your typing speed", bg="#F5F5F5", fg="#333333", font=("Arial", 12))
        self.speed_label.grid(row=10, column=0, sticky="w", padx=10, pady=2)
        
        self.speed_value_label = tk.Label(self.file_tab, text="80 wpm / 400 cpm", bg="#F5F5F5", fg="#333333", font=("Arial", 12))
        self.speed_value_label.grid(row=11, column=0, sticky="w", padx=10)
        
        self.speed_slider = tk.Scale(self.file_tab, from_=40, to=600, orient="horizontal", length=450, bg="#F5F5F5", fg="#333333", font=("Arial", 12), command=self.update_speed)
        self.speed_slider.set(80)
        self.speed_slider.grid(row=12, column=0, padx=10, sticky="ew")
        
        self.speed_range_frame = tk.Frame(self.file_tab, bg="#F5F5F5")
        self.speed_range_frame.grid(row=13, column=0, sticky="ew", padx=10)
        self.up_label = tk.Label(self.speed_range_frame, text="Up", bg="#F5F5F5", fg="#333333", font=("Arial", 10))
        self.up_label.pack(side="left")
        self.down_label = tk.Label(self.speed_range_frame, text="Down", bg="#F5F5F5", fg="#333333", font=("Arial", 10))
        self.down_label.pack(side="right")

        self.progress_label = tk.Label(self.file_tab, text="Progress", bg="#F5F5F5", fg="#333333", font=("Arial", 12))
        self.progress_label.grid(row=14, column=0, sticky="w", padx=10, pady=2)
        self.progress_bar = ttk.Progressbar(self.file_tab, orient="horizontal", length=450, mode="determinate", maximum=100)
        self.progress_bar.grid(row=15, column=0, padx=10, sticky="ew")

        self.status_label = tk.Label(self.file_tab, text="Ready", bg="#F5F5F5", fg="#333333", font=("Arial", 12, "italic"))
        self.status_label.grid(row=16, column=0, sticky="w", padx=10, pady=5)

        self.about_text = tk.Label(self.about_tab, text="Advanced AutoTyper\nVersion 1.0\nA tool to simulate human typing for code and text.", bg="#F5F5F5", fg="#333333", font=("Arial", 12), justify="center")
        self.about_text.pack(expand=True)

        style = ttk.Style()
        style.configure("TProgressbar", troughcolor="#F5F5F5", background="#00FF00", bordercolor="#D3D3D3", thickness=20)

        self.file_tab.grid_columnconfigure(0, weight=1)
        self.file_tab.grid_rowconfigure(1, weight=1)
        for i in range(16):
            self.file_tab.grid_rowconfigure(i, weight=0, minsize=30)

        self.root.update_idletasks()

    def toggle_idle_mode(self):
        self.is_idle = self.idle_mode_var.get()
        if self.is_idle:
            self.status_label.config(text="Idle")
            self.start_button.config(state="disabled")
            self.resume_button.config(state="disabled")
            self.stop_button.config(state="disabled")
            if self.is_typing:
                self.stop_typing()
        else:
            self.status_label.config(text="Ready")
            self.start_button.config(state="normal")
            self.resume_button.config(state="normal")
            self.stop_button.config(state="disabled")

    def toggle_pin_hotkey(self, event):
        if not self.is_pinned:
            self.status_label.config(text="Click on the window to pin to...")
            self.root.after(100, self.select_window_to_pin)
        else:
            self.is_pinned = False
            self.stop_pin_thread = True
            self.root.wm_attributes("-topmost", False)
            self.status_label.config(text="Unpinned")
            self.pinned_hwnd = None
        return "break"  # Consume the event to prevent 'U' from being typed

    def select_window_to_pin(self):
        hwnd = self.platform.get_window_at_cursor()
        if hwnd:
            self.pinned_hwnd = hwnd
            self.is_pinned = True
            self.stop_pin_thread = False
            self.status_label.config(text=f"Pinned to window: {win32gui.GetWindowText(hwnd)}")
            self.root.wm_attributes("-topmost", True)
            self.pin_thread = threading.Thread(target=self.update_window_position, daemon=True)
            self.pin_thread.start()
        else:
            self.status_label.config(text="Failed to select window, try again")

    def update_window_position(self):
        screen_left, screen_top, screen_right, screen_bottom = self.platform.get_screen_bounds()
        while self.is_pinned and not self.stop_pin_thread:
            try:
                if self.pinned_hwnd and win32gui.IsWindow(self.pinned_hwnd):
                    rect = self.platform.get_window_position(self.pinned_hwnd)
                    if rect:
                        target_x, target_y, target_right, target_bottom = rect
                        new_x = target_right + 10
                        new_y = target_y
                        new_x = max(screen_left, min(new_x, screen_right - 600))
                        new_y = max(screen_top, min(new_y, screen_bottom - 600))
                        self.root.geometry(f"600x600+{int(new_x)}+{int(new_y)}")
                else:
                    self.is_pinned = False
                    self.stop_pin_thread = True
                    self.root.after(0, lambda: self.status_label.config(text="Pinned window closed"))
                    self.root.after(0, lambda: self.root.wm_attributes("-topmost", False))
                    break
                time.sleep(0.1)
            except Exception as e:
                self.root.after(0, lambda: self.status_label.config(text=f"Error pinning: {e}"))
                with open("autotyper.log", "a", encoding="utf-8") as f:
                    f.write(f"Error pinning window: {e}\n")
                break

    def open_file(self):
        try:
            file_path = filedialog.askopenfilename(filetypes=[("Supported Files", "*.txt *.py *.json *.yml *.xml *.csv *.md *.ini *.c *.cpp *.h")])
            if not file_path:
                return
            with open(file_path, "rb") as f:
                raw = f.read(1024)
                encoding = chardet.detect(raw)['encoding']
                if encoding not in ['utf-8', 'utf-16', 'ascii']:
                    self.status_label.config(text="Error: Unsupported file encoding")
                    return
            self.file_path = file_path
            with open(file_path, "r", encoding=encoding) as f:
                self.text_to_type = []
                self.total_chars = 0
                while True:
                    chunk = f.read(self.chunk_size)
                    if not chunk:
                        break
                    self.text_to_type.append(chunk)
                    self.total_chars += len(chunk)
                
                # Display first 1000 characters in text box
                self.text_box.delete("1.0", tk.END)
                self.text_box.insert(tk.END, self.text_to_type[0][:1000])
                
            self.status_label.config(text="File loaded")
            self.progress_bar['value'] = 0
        except Exception as e:
            self.status_label.config(text=f"Error loading file: {e}")
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error loading file: {e}\n")

    def handle_drop(self, event):
        try:
            file_path = self.root.tk.splitlist(event.data)[0]
            if file_path.startswith("{") and file_path.endswith("}"):
                file_path = file_path[1:-1]
            with open(file_path, "rb") as f:
                raw = f.read(1024)
                encoding = chardet.detect(raw)['encoding']
                if encoding not in ['utf-8', 'utf-16', 'ascii']:
                    self.status_label.config(text="Error: Unsupported file encoding")
                    return
            self.file_path = file_path
            with open(file_path, "r", encoding=encoding) as f:
                self.text_to_type = []
                self.total_chars = 0
                while True:
                    chunk = f.read(self.chunk_size)
                    if not chunk:
                        break
                    self.text_to_type.append(chunk)
                    self.total_chars += len(chunk)
                
                # Display first 1000 characters in text box
                self.text_box.delete("1.0", tk.END)
                self.text_box.insert(tk.END, self.text_to_type[0][:1000])
                
            self.status_label.config(text="File loaded")
            self.progress_bar['value'] = 0
        except Exception as e:
            self.status_label.config(text=f"Error loading dropped file: {e}")
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error loading dropped file: {e}\n")

    def start_typing(self):
        if self.is_idle:
            self.status_label.config(text="Cannot start typing in Idle mode")
            return
        try:
            if not self.text_to_type and not self.text_box.get("1.0", tk.END).strip():
                self.status_label.config(text="No text to type")
                return
            if not self.text_to_type:
                self.text_to_type = [self.text_box.get("1.0", tk.END)]
                self.total_chars = len(self.text_to_type[0])
            self.current_pos = 0
            self.is_typing = True
            self.is_paused = False
            self.pause_event.set()
            self.start_button.config(state="disabled")
            self.resume_button.config(state="disabled")
            self.stop_button.config(state="normal")
            delay = int(self.delay_spinbox.get())
            self.status_label.config(text=f"Starting in {delay} seconds...")
            if self.lock_window_var.get():
                self.target_window_title = self.platform.get_window_title()
            threading.Thread(target=self.type_text, daemon=True).start()
            keyboard.on_press_key("p", self.toggle_pause)
            keyboard.on_press_key("ctrl+shift+p", self.toggle_pause)
            keyboard.on_press_key("ctrl+shift+s", self.stop_typing)
        except Exception as e:
            self.status_label.config(text=f"Error starting typing: {e}")
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error starting typing: {e}\n")

    def resume_typing(self):
        if self.is_idle:
            self.status_label.config(text="Cannot resume typing in Idle mode")
            return
        try:
            if not self.load_position():
                self.status_label.config(text="No saved state to resume")
                return
            if not self.text_to_type and not self.text_box.get("1.0", tk.END).strip():
                self.status_label.config(text="No text to type")
                return
            if not self.text_to_type:
                self.text_to_type = [self.text_box.get("1.0", tk.END)]
                self.total_chars = len(self.text_to_type[0])
            self.is_typing = True
            self.is_paused = False
            self.pause_event.set()
            self.start_button.config(state="disabled")
            self.resume_button.config(state="disabled")
            self.stop_button.config(state="normal")
            self.status_label.config(text=f"Resuming from position {self.current_pos}...")
            self.update_progress()
            if self.lock_window_var.get():
                self.target_window_title = self.platform.get_window_title()
            threading.Thread(target=self.type_text, daemon=True).start()
            keyboard.on_press_key("p", self.toggle_pause)
            keyboard.on_press_key("ctrl+shift+p", self.toggle_pause)
            keyboard.on_press_key("ctrl+shift+s", self.stop_typing)
        except Exception as e:
            self.status_label.config(text=f"Error resuming typing: {e}")
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error resuming typing: {e}\n")

    def type_text(self):
        try:
            loops = int(self.loops_spinbox.get())
            delay = int(self.delay_spinbox.get())
            time.sleep(delay)
            
            # Load typing profile
            profile = self.profiles[self.current_profile]
            base_wpm = int(self.speed_slider.get())
            correction_chance = profile["correction_chance"]
            pause_min, pause_max = profile["pause_duration"]
            
            # Enhanced realism parameters
            if self.max_realism_var.get():
                correction_chance = max(correction_chance, 0.08)
                self.typing_behavior["error_rate"] = 0.05
                self.typing_behavior["pause_frequency"] = 0.08
            
            # Calculate base timing parameters
            avg_char_delay = 60.0 / (base_wpm * 5)  # Average delay per character
            sigma = avg_char_delay * self.typing_behavior["speed_variation"]
            
            # Initialize context tracking
            recent_context = ""
            in_word = False
            in_sentence = False
            in_paragraph = False
            last_char = ''
            
            for _ in range(loops):
                chunk_idx = self.current_pos // self.chunk_size
                pos_in_chunk = self.current_pos % self.chunk_size
                last_check = time.time()
                
                while self.is_typing and chunk_idx < len(self.text_to_type):
                    chunk = self.text_to_type[chunk_idx]
                    while self.is_typing and pos_in_chunk < len(chunk):
                        if not self.is_paused:
                            # Window verification
                            if self.lock_window_var.get() and time.time() - last_check >= 2:
                                current_title = self.platform.get_window_title()
                                if current_title and self.target_window_title and current_title != self.target_window_title:
                                    self.is_typing = False
                                    self.current_pos = chunk_idx * self.chunk_size + pos_in_chunk
                                    self.save_position()
                                    self.root.after(0, lambda: self.status_label.config(text="Target window changed, please reselect"))
                                    self.root.after(0, lambda: self.start_button.config(state="normal"))
                                    self.root.after(0, lambda: self.resume_button.config(state="normal"))
                                    self.root.after(0, lambda: self.stop_button.config(state="disabled"))
                                    return
                                last_check = time.time()
                            
                            char = chunk[pos_in_chunk]
                            
                            # Update context tracking
                            recent_context = (recent_context + char)[-20:]
                            
                            # Track word/sentence/paragraph boundaries
                            if char.isspace():
                                if in_word:
                                    # End of word
                                    in_word = False
                                    time.sleep(self.typing_behavior["word_delay"])
                                
                                if char == '\n':
                                    if in_paragraph:
                                        # End of paragraph
                                        in_paragraph = False
                                        time.sleep(self.typing_behavior["paragraph_delay"])
                                    elif in_sentence:
                                        # End of sentence
                                        in_sentence = False
                                        time.sleep(self.typing_behavior["sentence_delay"])
                            else:
                                if not in_word:
                                    # Start of word
                                    in_word = True
                                
                                if char in '.!?;:':
                                    # End of sentence
                                    in_sentence = True
                                    time.sleep(self.typing_behavior["sentence_delay"])
                            
                            # Track code structure for thinking pauses
                            if self.keywords.search(recent_context) and random.random() < 0.4:
                                # Thinking pause before complex constructs
                                time.sleep(self.typing_behavior["thinking_time"] * random.uniform(0.8, 1.2))
                            
                            # Random pauses for natural rhythm
                            if random.random() < self.typing_behavior["pause_frequency"]:
                                pause_time = random.uniform(*self.typing_behavior["pause_duration"])
                                time.sleep(pause_time)
                            
                            # Enhanced error simulation
                            if self.max_realism_var.get() and random.random() < self.typing_behavior["error_rate"]:
                                # Decide what type of error to make
                                error_type = random.choice([
                                    "case_flip", "adjacent_key", "omission", 
                                    "addition", "transposition", "skip_correction"
                                ])
                                
                                if error_type == "case_flip" and char.isalpha():
                                    # Case flip error
                                    wrong_char = char.upper() if char.islower() else char.lower()
                                    self.platform.type_character(wrong_char)
                                    time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                    self.platform.type_character('\b')
                                    time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                    self.platform.type_character(char)
                                
                                elif error_type == "adjacent_key":
                                    # Adjacent key error (simulate fat-fingering)
                                    adjacent_chars = {
                                        'a': 'sqzw', 'b': 'vghn', 'c': 'xdfv', 'd': 'serfcx',
                                        'e': 'wsdfr', 'f': 'dcvgtr', 'g': 'fvbhyt', 'h': 'gjbnyu',
                                        'i': 'ujklo', 'j': 'hknmui', 'k': 'jmloi', 'l': 'kpo',
                                        'm': 'njk', 'n': 'bhjm', 'o': 'iklp', 'p': 'ol',
                                        'q': 'wa', 'r': 'edft', 's': 'awedxz', 't': 'rfgy',
                                        'u': 'yhji', 'v': 'cfgb', 'w': 'qase', 'x': 'zsdc',
                                        'y': 'tghju', 'z': 'asx'
                                    }
                                    if char.lower() in adjacent_chars:
                                        wrong_char = random.choice(adjacent_chars[char.lower()])
                                        self.platform.type_character(wrong_char)
                                        time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                        self.platform.type_character('\b')
                                        time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                        self.platform.type_character(char)
                                    else:
                                        # Fallback to case flip if no adjacent keys defined
                                        if char.isalpha():
                                            wrong_char = char.upper() if char.islower() else char.lower()
                                            self.platform.type_character(wrong_char)
                                            time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                            self.platform.type_character('\b')
                                            time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                            self.platform.type_character(char)
                                
                                elif error_type == "omission" and random.random() < 0.7:
                                    # Omission error (skip character)
                                    # Sometimes we just skip the character without correction
                                    time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                
                                elif error_type == "addition":
                                    # Addition error (extra character)
                                    extra_chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()_+-=[]{}|;:,.<>?/~`"
                                    wrong_char = random.choice(extra_chars)
                                    self.platform.type_character(wrong_char)
                                    time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                    self.platform.type_character('\b')
                                    time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                    self.platform.type_character(char)
                                
                                elif error_type == "transposition" and pos_in_chunk > 0 and last_char != '':
                                    # Transposition error (swap characters)
                                    # Type current character first
                                    self.platform.type_character(char)
                                    time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                    
                                    # Backspace both characters
                                    self.platform.type_character('\b')
                                    time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                    self.platform.type_character('\b')
                                    time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                    
                                    # Type in correct order
                                    self.platform.type_character(last_char)
                                    time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                    self.platform.type_character(char)
                                
                                elif error_type != "skip_correction":
                                    # Default correction behavior
                                    if char.isalpha():
                                        wrong_char = char.upper() if char.islower() else char.lower()
                                        self.platform.type_character(wrong_char)
                                        time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                        self.platform.type_character('\b')
                                        time.sleep(max(0.01, random.gauss(avg_char_delay, sigma)))
                                        self.platform.type_character(char)
                            
                            else:
                                # Normal typing without errors
                                self.platform.type_character(char)
                            
                            # Calculate variable typing speed with Gaussian distribution
                            char_delay = max(0.01, random.gauss(avg_char_delay, sigma))
                            
                            # Additional delay for complex characters
                            if char in '!@#$%^&*()_+-=[]{}|;:",.<>?/~`':
                                char_delay *= 1.3
                            
                            time.sleep(char_delay)
                            
                            # Update position and state
                            pos_in_chunk += 1
                            self.current_pos = chunk_idx * self.chunk_size + pos_in_chunk
                            self.update_progress()
                            last_char = char
                        else:
                            self.pause_event.wait()
                    chunk_idx += 1
                    pos_in_chunk = 0
                if not self.is_typing:
                    break
                self.current_pos = 0
                chunk_idx = 0
                pos_in_chunk = 0
            if self.is_typing:
                self.delete_state_file()
                self.stop_typing()
        except Exception as e:
            self.root.after(0, lambda: self.status_label.config(text=f"Error: {str(e)}"))
            self.root.after(0, lambda: self.stop_typing())
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Critical typing error: {e}\n")

    def update_progress(self):
        if self.total_chars > 0:
            # Calculate progress based on current position
            progress = (self.current_pos / self.total_chars) * 100
            
            # Update progress bar in main thread
            self.root.after(0, lambda: self.progress_bar.configure(value=min(progress, 100)))
            
            # Update status in main thread
            self.root.after(0, lambda: self.status_label.config(
                text=f"Typing: {min(progress, 100):.1f}% complete | Position: {self.current_pos}/{self.total_chars}"
            ))

    def toggle_pause(self, event):
        try:
            if self.is_typing and not self.is_paused:
                self.is_paused = True
                self.pause_event.clear()
                self.root.after(0, lambda: self.status_label.config(text="Paused"))
                self.save_position()
            elif self.is_typing and self.is_paused:
                self.is_paused = False
                self.pause_event.set()
                self.root.after(0, lambda: self.status_label.config(text="Typing..."))
        except Exception as e:
            self.root.after(0, lambda: self.status_label.config(text=f"Error toggling pause: {e}"))
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error toggling pause: {e}\n")

    def stop_typing(self, event=None):
        try:
            self.is_typing = False
            self.is_paused = False
            self.pause_event.set()
            keyboard.unhook_all()
            
            # Update UI in main thread
            self.root.after(0, lambda: self.start_button.config(state="normal"))
            self.root.after(0, lambda: self.resume_button.config(state="normal"))
            self.root.after(0, lambda: self.stop_button.config(state="disabled"))
            self.root.after(0, lambda: self.status_label.config(text="Typing Stopped!"))
            
            # Reset progress if completed
            if self.current_pos >= self.total_chars:
                self.root.after(0, lambda: self.progress_bar.configure(value=0))
                self.current_pos = 0
        except Exception as e:
            self.status_label.config(text=f"Error stopping typing: {e}")
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error stopping typing: {e}\n")

    def verify_window(self) -> bool:
        try:
            current_title = self.platform.get_window_title()
            if current_title and self.target_window_title:
                return current_title == self.target_window_title
            return True
        except Exception as e:
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error verifying window: {e}\n")
            return False

    def save_position(self):
        try:
            state = {"position": self.current_pos, "file_path": self.file_path}
            with open(self.saved_pos_file, "w", encoding="utf-8") as f:
                json.dump(state, f)
        except Exception as e:
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error saving position: {e}\n")

    def load_position(self) -> bool:
        try:
            if os.path.exists(self.saved_pos_file):
                with open(self.saved_pos_file, "r", encoding="utf-8") as f:
                    state = json.load(f)
                self.current_pos = state["position"]
                self.file_path = state.get("file_path")
                if self.file_path and os.path.exists(self.file_path):
                    with open(self.file_path, "r", encoding="utf-8") as f:
                        self.text_to_type = []
                        self.total_chars = 0
                        while True:
                            chunk = f.read(self.chunk_size)
                            if not chunk:
                                break
                            self.text_to_type.append(chunk)
                            self.total_chars += len(chunk)
                return True
            return False
        except Exception as e:
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error loading position: {e}\n")
            return False

    def delete_state_file(self):
        try:
            if os.path.exists(self.saved_pos_file):
                os.remove(self.saved_pos_file)
        except Exception as e:
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error deleting state file: {e}\n")

    def update_speed(self, value):
        try:
            wpm = int(value)
            cpm = wpm * 5
            self.speed_value_label.config(text=f"{wpm} wpm / {cpm} cpm")
        except Exception as e:
            self.status_label.config(text=f"Error updating speed: {e}")
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error updating speed: {e}\n")

    def load_profiles(self):
        try:
            if os.path.exists("autotyper_profiles.json"):
                with open("autotyper_profiles.json", "r", encoding="utf-8") as f:
                    self.profiles.update(json.load(f))
        except Exception as e:
            with open("autotyper.log", "a", encoding="utf-8") as f:
                f.write(f"Error loading profiles: {e}\n")

if __name__ == "__main__":
    if os.name == "nt":
        root = TkinterDnD.Tk()
        app = AutoTyperGUI(root)
        root.mainloop()