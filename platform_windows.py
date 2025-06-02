import win32gui
import keyboard

class PlatformWindows:
    @staticmethod
    def get_window_title():
        try:
            hwnd = win32gui.GetForegroundWindow()
            return win32gui.GetWindowText(hwnd)
        except Exception as e:
            with open("autotyper.log", "a") as f:
                f.write(f"Error getting window title: {e}\n")
            return None

    @staticmethod
    def type_character(char):
        try:
            keyboard.write(char)
        except Exception as e:
            with open("autotyper.log", "a") as f:
                f.write(f"Error typing character '{char}': {e}\n")