"""Nova — a local Windows voice assistant.

Run:  venv\\Scripts\\python.exe main.py
"""

import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Nova must start on a computer with little free memory. These flags cut the
# number of browser helper processes and the size of the page heap. They are
# read by WebView2, so they must be set before the window is created.
os.environ.setdefault(
    "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS",
    " ".join(
        (
            "--disable-gpu",
            "--renderer-process-limit=1",
            "--process-per-site",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-breakpad",
            "--no-first-run",
            "--js-flags=--max-old-space-size=48",
            "--disk-cache-size=1048576",
        )
    ),
)

import webview                                # noqa: E402

from core.assistant import Assistant          # noqa: E402


class Api:
    """Methods the page can call with pywebview.api.<name>()."""

    def __init__(self):
        self._assistant = None

    def attach(self, assistant):
        self._assistant = assistant

    def ask(self, text):
        if self._assistant:
            self._assistant.ask(text or "")
        return True

    def listen(self):
        if self._assistant:
            self._assistant.start_listen()
        return True

    def stop(self):
        if self._assistant:
            self._assistant.stop_all()
        return True

    def set_mute(self, muted):
        if self._assistant:
            self._assistant.set_muted(bool(muted))
        return True

    def set_wake(self, enabled):
        if self._assistant:
            self._assistant.set_wake(bool(enabled))
        return True

    def status(self):
        return self._assistant.status() if self._assistant else {}

    def set_view(self, view):
        """Compact view shows the orb only; full view shows the conversation."""
        window = webview.windows[0]
        width, height = full_size() if view == "full" else COMPACT_SIZE
        width, height = on_screen_size(window, width, height)
        window.resize(width, height)
        time.sleep(0.08)
        keep_on_screen(window)
        return True

    def pull_model(self, name):
        if self._assistant:
            self._assistant.download_model(name)
        return True

    def minimize(self):
        window = webview.windows[0]
        window.minimize()
        return True

    def close(self):
        if self._assistant:
            self._assistant.shutdown()
        webview.windows[0].destroy()
        return True


COMPACT_SIZE = (300, 300)
MARGIN = 24


def free_gb():
    """Free memory in GB, or -1 when it cannot be read."""
    try:
        import psutil

        return psutil.virtual_memory().available / 1e9
    except Exception:                              # noqa: BLE001
        return -1.0


def trim_memory():
    """Hand this process's unused pages back to Windows before the browser starts."""
    try:
        import ctypes

        ctypes.windll.psapi.EmptyWorkingSet(ctypes.windll.kernel32.GetCurrentProcess())
    except Exception:                              # noqa: BLE001
        pass


def full_size():
    """Full window size, always fitting on this screen."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        return max(680, min(1120, width - 160)), max(520, min(780, height - 110))
    except Exception:                              # noqa: BLE001
        return 1000, 700


def screen_box():
    """The screen Nova may use: width, height, x, y."""
    try:
        screen = webview.screens[0]
        return screen.width, screen.height, screen.x, screen.y
    except Exception:                              # noqa: BLE001
        return 1280, 760, 0, 0


def on_screen_size(window, width, height):
    """Shrink a size so the window fits on the screen."""
    screen_w, screen_h, _, _ = screen_box()
    return min(width, screen_w - MARGIN), min(height, screen_h - MARGIN - 40)


def keep_on_screen(window):
    """Move the window back if a resize pushed it off the screen."""
    try:
        screen_w, screen_h, screen_x, screen_y = screen_box()
        x, y = window.x, window.y
        max_x = max(screen_x, screen_x + screen_w - window.width - MARGIN)
        max_y = max(screen_y, screen_y + screen_h - window.height - MARGIN)
        new_x = min(max(x, screen_x), max_x)
        new_y = min(max(y, screen_y), max_y)
        if (new_x, new_y) != (x, y):
            window.move(new_x, new_y)
    except Exception:                              # noqa: BLE001
        pass


def main():
    api = Api()
    width, height = COMPACT_SIZE
    window = webview.create_window(
        "Nova",
        os.path.join(ROOT, "ui", "index.html"),
        js_api=api,
        width=width,
        height=height,
        min_size=(280, 280),
        frameless=True,
        easy_drag=True,
        background_color="#05060b",
        text_select=True,
        hidden=True,
    )
    assistant = Assistant(window)
    api.attach(assistant)
    window.events.loaded += assistant.on_ui_ready

    def show_later():
        """Never leave the window hidden, even if the page is slow."""
        time.sleep(12)
        try:
            window.show()
        except Exception:                          # noqa: BLE001
            pass

    threading.Thread(target=show_later, daemon=True).start()

    free = free_gb()
    if free >= 0:
        print(f"[nova] free memory before start: {free:.2f} GB", flush=True)
    trim_memory()

    webview.start(debug=os.environ.get("NOVA_DEBUG") == "1")


if __name__ == "__main__":
    main()
