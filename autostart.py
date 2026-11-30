# Starting the application when the user logs in (Windows and Linux)

import os
import sys

from config import APP_NAME, APP_TITLE

# Argument given by the autostart entry: start hidden in the tray
TRAY_ARG = "--tray"

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_LINUX_FILE = os.path.join(os.environ.get("XDG_CONFIG_HOME")
                           or os.path.join(os.path.expanduser("~"), ".config"),
                           "autostart", f"{APP_NAME}.desktop")


def autostart_supported() -> bool:
    return sys.platform in ("win32", "linux")


def _command() -> list[str]:
    """Command starting this copy of the application hidden in the tray: the built
    executable, or pythonw with main_window.pyw when it runs from the sources."""
    if getattr(sys, "frozen", False):
        return [sys.executable, TRAY_ARG]
    python = sys.executable
    if sys.platform == "win32":
        windowless = os.path.join(os.path.dirname(python), "pythonw.exe")
        if os.path.exists(windowless):
            python = windowless
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main_window.pyw")
    return [python, script, TRAY_ARG]


def _quoted(command: list[str]) -> str:
    return " ".join(f'"{part}"' if " " in part else part for part in command)


def _read() -> str | None:
    """The command saved in the system, None when autostart is off."""
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                return winreg.QueryValueEx(key, APP_NAME)[0]
        except OSError:
            return None
    if sys.platform == "linux":
        try:
            with open(_LINUX_FILE, encoding="utf-8") as f:
                for line in f:
                    if line.startswith("Exec="):
                        return line[len("Exec="):].strip()
        except OSError:
            return None
    return None


def autostart_enabled() -> bool:
    return _read() is not None


def set_autostart(enabled: bool):
    """Adds or removes the autostart entry of the current user. Raises OSError."""
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _quoted(_command()))
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
    elif sys.platform == "linux":
        if enabled:
            os.makedirs(os.path.dirname(_LINUX_FILE), exist_ok=True)
            with open(_LINUX_FILE, "w", encoding="utf-8") as f:
                f.write("[Desktop Entry]\n"
                        "Type=Application\n"
                        f"Name={APP_TITLE}\n"
                        f"Exec={_quoted(_command())}\n"
                        "X-GNOME-Autostart-enabled=true\n")
        elif os.path.exists(_LINUX_FILE):
            os.remove(_LINUX_FILE)


def refresh_autostart():
    """When autostart is on but points to another place (the program was moved or
    updated somewhere else), it's updated to this copy. Only the built application does
    it, so running the sources never takes over the entry. Errors are ignored."""
    if not getattr(sys, "frozen", False):
        return
    try:
        saved = _read()
        if saved is not None and saved != _quoted(_command()):
            set_autostart(True)
    except Exception:
        pass
