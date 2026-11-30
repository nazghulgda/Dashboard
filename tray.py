# Icon in the system tray (notification area): the application keeps running
# there when its window is closed

import queue
import sys
import threading

from config import APP_NAME, APP_TITLE, ASSETS_DIR

# macOS: pystray needs the main thread there, which Tk already uses
SUPPORTED_PLATFORM = sys.platform in ("win32", "linux")

pystray = None
if SUPPORTED_PLATFORM:
    try:
        import pystray
        from PIL import Image
    except Exception:   # library missing or no tray backend on this system
        pystray = None


def tray_available() -> bool:
    return pystray is not None and SUPPORTED_PLATFORM


def _load_image():
    for path in (ASSETS_DIR / "png" / "app-64.png", ASSETS_DIR / "app.ico"):
        if path.exists():
            return Image.open(path)
    return Image.new("RGB", (64, 64), "#4a90d9")


class TrayIcon:
    """Tray icon with a menu: Open (also a double click), Reminders, Quit.
    pystray runs in its own thread, while Tk may only be used from the main one,
    so menu clicks go through a queue which the Tk loop reads (root.after)."""

    POLL_MS = 200

    def __init__(self, root, on_open, on_reminders, on_quit):
        self.root = root
        self._actions = queue.Queue()
        self._icon = None
        self._handlers = {"open": on_open, "reminders": on_reminders, "quit": on_quit}

    def start(self) -> bool:
        """Shows the icon. Returns False when the tray can't be used here."""
        if not tray_available() or self._icon is not None:
            return self._icon is not None
        try:
            put = self._actions.put
            menu = pystray.Menu(
                pystray.MenuItem(f"Open {APP_TITLE}", lambda: put("open"), default=True),
                pystray.MenuItem("Reminders", lambda: put("reminders")),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", lambda: put("quit")),
            )
            self._icon = pystray.Icon(APP_NAME, _load_image(), APP_TITLE, menu)
            threading.Thread(target=self._icon.run, daemon=True).start()
        except Exception:
            self._icon = None
            return False
        self.root.after(self.POLL_MS, self._poll)
        return True

    @property
    def running(self) -> bool:
        return self._icon is not None

    def _poll(self):
        if self._icon is None:
            return
        try:
            while True:
                action = self._actions.get_nowait()
                handler = self._handlers.get(action)
                if handler:
                    handler()
        except queue.Empty:
            pass
        if self._icon is not None:
            self.root.after(self.POLL_MS, self._poll)

    def notify(self, message: str, title: str = APP_TITLE):
        """System notification next to the icon, where the system supports it."""
        if self._icon is None:
            return
        try:
            if getattr(self._icon, "HAS_NOTIFICATION", False):
                self._icon.notify(message, title)
        except Exception:
            pass

    def stop(self):
        if self._icon is None:
            return
        icon, self._icon = self._icon, None
        try:
            icon.stop()
        except Exception:
            pass
