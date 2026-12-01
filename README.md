# Windows Desktop Automation Utilities

Two lightweight Windows GUI utilities for automated text entry and browser scroll testing:

1. **`autotyper.py`** — Tkinter-based text-entry tool with configurable WPM cadence, preset typing profiles, window-focus locking, resumable JSON state, and global hotkey controls (`Ctrl+Shift+P` to pause/resume, `Ctrl+Shift+S` to stop).
2. **`autoscroller.py`** — PyQt6 browser scroll utility that locates an open browser window via Win32 handles and dispatches eased `WM_MOUSEWHEEL` scroll cycles on a configurable interval.

## Project Structure

```text
.
├── autotyper.py            # Text-entry automation core and Tkinter GUI
├── autoscroller.py         # Browser auto-scroller worker and PyQt6 GUI
├── platform_windows.py     # Win32 window inspection and keyboard wrapper
├── profiles.json           # Preset WPM and correction-rate profiles
├── autotyper.spec          # PyInstaller spec for autotyper
├── autoscroller.spec       # PyInstaller spec for autoscroller
├── requirements.txt        # Runtime dependencies (Windows)
├── requirements-build.txt  # PyInstaller packaging dependency
└── tests/
    └── test_automation.py  # Unit tests for state, file handling, and timing logic
```

## Setup (Windows)

```bash
pip install -r requirements.txt
```

## Usage

### AutoTyper

```bash
python autotyper.py
```

- Paste text, open a file, or drag and drop a text/code file.
- Enable **Pause if active target window changes** to pause automatically if focus leaves the target window.
- Global hotkeys: `Ctrl+Shift+P` (pause/resume) and `Ctrl+Shift+S` (stop and save progress).

### Browser Auto-Scroller

```bash
python autoscroller.py
```

- Select an open Chrome, Edge, or Firefox window and set the start delay and cycle interval.

## Testing

```bash
python -m unittest discover -s tests -v
```

## Notes

- Both utilities rely on Win32 APIs (`pywin32`) and are designed for Windows only.
- Global hotkeys via `keyboard` may require elevated privileges depending on the target window's integrity level.
