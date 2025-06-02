import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinterdnd2 import DND_FILES, TkinterDnD
import threading
import time
import os
import random
import re
import json
import win32gui
import win32process
import keyboard
import chardet
import ctypes

class PlatformWindows:
    def __init__(self):
        self.log_file = "autotyper.log"

    def get_window_title(self):
        try:
            hwnd = win32gui.GetForegroundWindow()
            return win32gui.GetWindowText(hwnd)
        except Exception as e:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(f"Error getting window title: {e}\n")
            return None

    def type_character(self, char):
        try:
            keyboard.write(char)
        except Exception as e:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(f"Error typing character '{char}': {e}\n")

class AutoTyperGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Advanced AutoTyper v3.0")
        self.root.geometry("700x600")
        self.platform = PlatformWindows()

        self.is_typing = False
        self.is_paused = False
        self.current_pos = 0
        self.text_to_type = ""
        self.keywords = re.compile(r'\b(class|def|for|while|if|else|return)\b')
        self.saved_pos_file = "autotyper_state.json"
        self.lock_window_var = tk.BooleanVar()
        self.target_window_title = None

        self.setup_gui()
        self.load_position()

    def setup_gui(self):
        self.text_box = tk.Text(self.root, height=15)
        self.text_box.pack(fill="both", expand=True, padx=10, pady=10)
        
        btn_frame = tk.Frame(self.root)
        btn_frame.pack(pady=5)
        
        self.open_btn = tk.Button(btn_frame, text="Open File", command=self.open_file)
        self.open_btn.pack(side="left", padx=5)

        self.start_btn = tk.Button(btn_frame, text="Start Typing", command=self.start_typing)
        self.start_btn.pack(side="left", padx=5)

        self.resume_btn = tk.Button(btn_frame, text="Resume", command=self.resume_typing)
        self.resume_btn.pack(side="left", padx=5)

        self.stop_btn = tk.Button(btn_frame, text="Stop", command=self.stop_typing)
        self.stop_btn.pack(side="left", padx=5)

        self.pause_btn = tk.Button(btn_frame, text="Pause/Unpause", command=self.toggle_pause)
        self.pause_btn.pack(side="left", padx=5)

        self.max_realism_var = tk.BooleanVar()
        self.realism_check = tk.Checkbutton(self.root, text="Max Realism", variable=self.max_realism_var)
        self.realism_check.pack()

        self.lock_window_check = tk.Checkbutton(self.root, text="Lock to Active Window", variable=self.lock_window_var)
        self.lock_window_check.pack()

        self.loops_label = tk.Label(self.root, text="Loops:")
        self.loops_label.pack()
        self.loops_spinbox = tk.Spinbox(self.root, from_=1, to=10, width=5)
        self.loops_spinbox.pack()

        self.delay_label = tk.Label(self.root, text="Start Delay (seconds):")
        self.delay_label.pack()
        self.delay_spinbox = tk.Spinbox(self.root, from_=0, to=10, width=5)
        self.delay_spinbox.pack()
        self.delay_spinbox.delete(0, "end")
        self.delay_spinbox.insert(0, "3")

        self.speed_label = tk.Label(self.root, text="Typing Speed (WPM):")
        self.speed_label.pack()
        self.speed_slider = tk.Scale(self.root, from_=40, to=200, orient="horizontal")
        self.speed_slider.set(80)
        self.speed_slider.pack(fill="x", padx=20)

        self.status_label = tk.Label(self.root, text="Ready")
        self.status_label.pack(pady=5)

    def open_file(self):
        file_path = filedialog.askopenfilename(filetypes=[("Text Files", "*.txt")])
        if not file_path:
            return
        with open(file_path, "r", encoding="utf-8") as f:
            self.text_to_type = f.read()
        self.text_box.delete("1.0", tk.END)
        self.text_box.insert(tk.END, self.text_to_type)
        self.status_label.config(text="File loaded.")

    def start_typing(self):
        if not self.text_to_type:
            self.text_to_type = self.text_box.get("1.0", tk.END)
        if self.lock_window_var.get():
            self.target_window_title = self.platform.get_window_title()
        self.is_typing = True
        self.is_paused = False
        self.current_pos = 0
        threading.Thread(target=self.type_text).start()

    def resume_typing(self):
        if self.lock_window_var.get():
            self.target_window_title = self.platform.get_window_title()
        self.is_typing = True
        self.is_paused = False
        threading.Thread(target=self.type_text).start()

    def toggle_pause(self):
        self.is_paused = not self.is_paused
        self.status_label.config(text="Paused" if self.is_paused else "Typing...")

    def stop_typing(self):
        self.is_typing = False
        self.save_position()
        self.status_label.config(text="Stopped")

    def calculate_delay(self, base_delay, sigma):
        return max(0.01, random.gauss(base_delay, sigma))

    def type_text(self):
        loops = int(self.loops_spinbox.get())
        start_delay = int(self.delay_spinbox.get())
        time.sleep(start_delay)
        base_wpm = self.speed_slider.get()
        correction_chance = 0.05 if self.max_realism_var.get() else 0.0
        base_delay = 60 / (base_wpm * 5)
        sigma = base_delay * 0.1
        pause_min, pause_max = 0.5, 2.0

        for _ in range(loops):
            while self.current_pos < len(self.text_to_type) and self.is_typing:
                if self.is_paused:
                    time.sleep(0.1)
                    continue

                if self.lock_window_var.get():
                    current_title = self.platform.get_window_title()
                    if current_title != self.target_window_title:
                        self.is_typing = False
                        self.save_position()
                        self.status_label.config(text="Window changed. Stopped.")
                        return

                char = self.text_to_type[self.current_pos]
                context = self.text_to_type[max(0, self.current_pos - 20):self.current_pos]

                if self.max_realism_var.get() and random.random() < correction_chance:
                    wrong_char = char.upper() if char.islower() else char.lower()
                    self.platform.type_character(wrong_char)
                    time.sleep(self.calculate_delay(base_delay, sigma))
                    self.platform.type_character("\b")
                    time.sleep(self.calculate_delay(base_delay, sigma))
                    self.platform.type_character(char)
                else:
                    self.platform.type_character(char)

                self.current_pos += 1
                time.sleep(self.calculate_delay(base_delay, sigma))

                if self.max_realism_var.get():
                    if char in '.!?;:':
                        if random.random() < 0.3:
                            time.sleep(random.uniform(pause_min, pause_max))
                    elif self.keywords.search(context):
                        if random.random() < 0.4:
                            time.sleep(random.uniform(pause_min, pause_max))
                    elif char in '\n\r{}()':
                        if random.random() < 0.25:
                            time.sleep(random.uniform(pause_min * 0.5, pause_max * 0.5))

            self.current_pos = 0

        self.is_typing = False
        self.delete_state_file()
        self.status_label.config(text="Typing complete.")

    def save_position(self):
        state = {"position": self.current_pos, "text": self.text_to_type}
        with open(self.saved_pos_file, "w", encoding="utf-8") as f:
            json.dump(state, f)

    def load_position(self):
        if os.path.exists(self.saved_pos_file):
            with open(self.saved_pos_file, "r", encoding="utf-8") as f:
                state = json.load(f)
                self.current_pos = state.get("position", 0)
                self.text_to_type = state.get("text", "")
                self.text_box.delete("1.0", tk.END)
                self.text_box.insert(tk.END, self.text_to_type)
                self.status_label.config(text="Loaded previous session.")

    def delete_state_file(self):
        if os.path.exists(self.saved_pos_file):
            os.remove(self.saved_pos_file)

if __name__ == "__main__":
    root = TkinterDnD.Tk()
    app = AutoTyperGUI(root)
    root.mainloop()
