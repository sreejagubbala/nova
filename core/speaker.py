"""Nova's voice: offline Windows speech through pyttsx3.

All engine work happens on one worker thread because the SAPI engine does
not like being used from more than one thread.
"""

import queue
import re
import threading

VOICE_HINTS = ("zira", "aria", "hazel", "eva", "susan", "female")


def clean_text(text):
    """Remove things that sound bad when read out loud."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_#>|]", " ", text)
    text = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


class Speaker:
    def __init__(self, rate=178, volume=1.0):
        self.rate = rate
        self.volume = volume
        self.muted = False
        self.speaking = threading.Event()
        self._queue = queue.Queue()
        self._engine = None
        self._stop_flag = threading.Event()
        threading.Thread(target=self._worker, daemon=True).start()

    # ------------------------------------------------------------ engine
    def _init_engine(self):
        import pyttsx3

        engine = pyttsx3.init()
        engine.setProperty("rate", self.rate)
        engine.setProperty("volume", self.volume)
        try:
            voices = engine.getProperty("voices")
            chosen = voices[0].id if voices else None
            for voice in voices:
                name = f"{voice.name} {getattr(voice, 'id', '')}".lower()
                if any(hint in name for hint in VOICE_HINTS):
                    chosen = voice.id
                    break
            if chosen:
                engine.setProperty("voice", chosen)
        except Exception:                          # noqa: BLE001
            pass
        return engine

    def _worker(self):
        """Wait for the first sentence, then build the voice engine."""
        while True:
            text = self._queue.get()
            if text is None:
                continue
            if self.muted:
                continue
            if self._stop_flag.is_set():
                self._stop_flag.clear()
                continue
            self.speaking.set()
            if self._engine is None:
                try:
                    self._engine = self._init_engine()
                except Exception:              # noqa: BLE001
                    self._engine = None
            if self._engine is None:
                self.speaking.clear()
                continue
            try:
                self._engine.say(clean_text(text))
                self._engine.runAndWait()
            except Exception:                      # noqa: BLE001
                pass
            finally:
                self.speaking.clear()

    # ------------------------------------------------------------- public
    def say(self, text):
        text = clean_text(text or "")
        if not text or self.muted:
            return
        self._queue.put(text)

    def stop(self):
        """Stop talking and drop anything still queued."""
        self._stop_flag.set()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        if self._engine is not None:
            try:
                self._engine.stop()
            except Exception:                      # noqa: BLE001
                pass

    def set_muted(self, muted):
        self.muted = bool(muted)
        if self.muted:
            self.stop()

    def wait(self, timeout=20):
        self.speaking.wait(timeout)
        while not self._queue.empty():
            threading.Event().wait(0.1)
