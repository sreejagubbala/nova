"""The conductor: ties microphone, brain, voice and the window together."""

import json
import threading
import time

from . import listener, skills
from .brain import Brain, free_gb
from .speaker import Speaker

WAKE_PHRASE = "hey nova"
WAKE_MIN_FREE_GB = 1.1     # the wake word needs the speech model in memory


class Assistant:
    def __init__(self, window=None):
        self.window = window
        self.brain = Brain()
        self.speaker = Speaker()
        self.state = "booting"
        self.detail = ""
        self._busy = threading.Lock()
        self._listening = threading.Event()
        self._mic_lock = threading.Lock()
        self._abort_capture = threading.Event()
        self._wake_thread = None
        self.always_listen = False
        self._last_level = 0.0
        self._level_at = 0.0
        self._hotkey = None

    # ---------------------------------------------------------------- ui
    def emit(self, event, data=None):
        if not self.window:
            return
        try:
            payload = json.dumps(data or {})
            self.window.evaluate_js(
                f"window.nova && window.nova.emit({json.dumps(event)}, {payload})"
            )
        except Exception as exc:                   # noqa: BLE001
            print(f"[nova] emit failed ({event}): {exc!r}", flush=True)

    def set_state(self, state, detail=""):
        self.state = state
        self.detail = detail
        self.emit("state", {"state": state, "detail": detail})

    def status(self):
        return {
            "state": self.state,
            "model": self.brain.model or "none",
            "muted": self.speaker.muted,
            "wake": self.always_listen,
            "model_error": self.brain.error,
            "offer": self.brain.offer,
            "free_gb": round(free_gb(), 2),
            "speech_loaded": listener.loaded(),
        }

    # ------------------------------------------------------------- start
    def on_ui_ready(self):
        print("[nova] ui ready", flush=True)
        threading.Thread(target=self._reveal_window, daemon=True).start()
        # The speech model stays off disk until the first listen, so the
        # window can open on a computer with little free memory.
        threading.Thread(target=self._hotkey_listener, daemon=True).start()
        self.set_state("idle")
        self.emit("greeting",
            {
                "text": "Nova is online. Click the orb, or type below.",
                "model": self.brain.model or "no model",
            },
        )
        self.emit("info", self.status())
        if self.brain.offer:
            self.emit("offer", self.brain.offer)
        threading.Thread(target=self._start_wake_when_ready, daemon=True).start()

    def _start_wake_when_ready(self):
        """Turn the wake word on only when there is memory for it."""
        time.sleep(1.5)
        free = free_gb()
        if free < WAKE_MIN_FREE_GB:
            self.always_listen = False
            self.emit("info", self.status())
            self.emit(
                "toast",
                {"text": f"Wake word is off to save memory ({free:.1f} GB free). Press the mic button to turn it on."},
            )
            return
        self.set_wake(True)

    def _reveal_window(self):
        """Show the window only after the page has painted its first frame."""
        time.sleep(0.6)
        try:
            self.window.show()
        except Exception:                          # noqa: BLE001
            pass

    def _hotkey_listener(self):
        try:
            import keyboard

            self._hotkey = keyboard.add_hotkey("ctrl+alt+n", self.start_listen, suppress=False)
        except Exception:                          # noqa: BLE001
            self._hotkey = None

    # ------------------------------------------------------------ listen
    def start_listen(self):
        if self._busy.locked() or self._listening.is_set():
            self.emit("toast", {"text": "Nova is still working on the last one."})
            return
        if self.speaker.speaking.is_set():
            self.speaker.stop()
        self._abort_capture.set()          # stop a wake-word listen in progress
        threading.Thread(target=self._listen_once, daemon=True).start()

    def _level(self, value):
        now = time.time()
        self._last_level = self._last_level * 0.6 + value * 0.4
        if now - self._level_at < 0.06:
            return
        self._level_at = now
        self.emit("level", {"level": round(self._last_level, 4)})

    def _listen_once(self):
        if self._listening.is_set():
            return
        self._listening.set()
        if not self._mic_lock.acquire(timeout=4):
            self._listening.clear()
            self._abort_capture.clear()
            self.emit("toast", {"text": "The microphone is busy. Try again."})
            return
        self._abort_capture.clear()
        try:
            if not listener.loaded():
                self.set_state("listening", "Loading speech")
            listener.ensure_loading()
            listener.model_ready(60)
            self.set_state("listening", "Listening")
            audio = listener.record_until_silence(on_level=self._level)
            self.emit("level", {"level": 0.0})
            if audio is None:
                self.set_state("idle")
                self.emit("toast", {"text": "I did not hear anything."})
                return
            self.set_state("thinking", "Transcribing")
            text = listener.transcribe(audio)
            if not text:
                self.set_state("idle")
                self.emit("toast", {"text": "I could not make out the words."})
                return
            self.ask(text, spoken=True)
        except Exception as exc:                   # noqa: BLE001
            self.set_state("idle")
            self.emit("toast", {"text": f"Microphone error: {exc}"})
        finally:
            self._mic_lock.release()
            self._listening.clear()

    # --------------------------------------------------------------- ask
    def ask(self, text, spoken=False):
        text = (text or "").strip()
        if not text:
            return
        if not self._busy.acquire(blocking=False):
            self.emit("toast", {"text": "One moment, still working."})
            return
        threading.Thread(target=self._handle, args=(text, spoken), daemon=True).start()

    def _handle(self, text, spoken):
        try:
            self.emit("user", {"text": text, "voice": spoken})
            low = text.lower().strip(" .?!")

            if low in ("stop", "stop talking", "quiet", "shut up"):
                self.speaker.stop()
                self.set_state("idle")
                return
            if low in ("reset", "forget everything", "clear memory", "new conversation"):
                self.brain.reset()
                self._say_and_emit("Memory cleared. Fresh start.", "reset")
                return

            self.set_state("thinking", "Thinking")
            if not self.brain.model:
                self.brain.refresh()
                if self.brain.offer:
                    self.emit("offer", self.brain.offer)
            skill = skills.try_run(text, self)
            if skill:
                self._say_and_emit(skill["say"], skill["name"])
                if skill.get("path"):
                    self.emit("asset", {"path": skill["path"]})
                return

            self.emit("assistant_start", {})
            self.set_state("thinking", "Thinking")
            counter = {"n": 0}

            def on_token(token):
                self.emit("delta", {"text": token})
                counter["n"] += 1
                if counter["n"] == 1:
                    self.set_state("speaking", "Answering")

            def on_sentence(sentence):
                self.speaker.say(sentence)

            answer = self.brain.stream(text, on_token=on_token, on_sentence=on_sentence)
            self.emit("assistant_end", {"text": answer})
            if answer and not self.speaker.muted:
                self.set_state("speaking", "Speaking")
                self._settle_when_quiet()
            self.set_state("idle")
        except Exception as exc:                   # noqa: BLE001
            self.emit("assistant_end", {"text": f"Something went wrong: {exc}"})
            self.set_state("idle")
        finally:
            if self._busy.locked():
                self._busy.release()

    def _say_and_emit(self, text, name="skill"):
        self.emit("assistant_start", {})
        self.emit("delta", {"text": text})
        self.emit("assistant_end", {"text": text, "skill": name})
        self.set_state("speaking", "Speaking")
        self.speaker.say(text)
        self._settle_when_quiet()
        self.set_state("idle")

    def _settle_when_quiet(self):
        """Keep the orb in the speaking state while the voice is still talking."""
        started = time.time()
        while not self.speaker.speaking.is_set() and time.time() - started < 1.2:
            time.sleep(0.05)
        while self.speaker.speaking.is_set() and time.time() - started < 30:
            time.sleep(0.1)

    # ------------------------------------------------------- wake / mute
    def set_wake(self, enabled):
        self.always_listen = bool(enabled)
        self.emit("info", self.status())
        if self.always_listen and (self._wake_thread is None or not self._wake_thread.is_alive()):
            self._wake_thread = threading.Thread(target=self._wake_loop, daemon=True)
            self._wake_thread.start()

    def _wake_loop(self):
        listener.model_ready(45)
        while self.always_listen:
            if self._busy.locked() or self._listening.is_set() or self.speaker.speaking.is_set():
                time.sleep(0.35)
                continue
            if not self._mic_lock.acquire(blocking=False):
                time.sleep(0.3)
                continue
            text = ""
            try:
                self.set_state("idle", "Waiting for “Hey Nova”")
                text = listener.listen(
                    on_level=self._level,
                    start_timeout=2.5,
                    should_stop=self._abort_capture.is_set,
                )
            except Exception:                      # noqa: BLE001
                time.sleep(0.8)
            finally:
                self._mic_lock.release()
                self.emit("level", {"level": 0.0})
            if not self.always_listen:
                break
            self._handle_wake_text(text)

    def _handle_wake_text(self, text):
        if not text:
            return
        lowered = text.lower()
        for phrase in (WAKE_PHRASE, "nova"):
            if phrase in lowered:
                rest = lowered.split(phrase, 1)[1].strip(" ,.")
                if rest:
                    self.ask(rest, spoken=True)
                else:
                    self.start_listen()
                return

    def download_model(self, name):
        """Download a small model in the background and report progress."""
        if not name:
            return False

        def work():
            self.emit("download", {"phase": "start", "text": f"Downloading {name}…"})

            def progress(text, percent):
                self.emit("download", {"phase": "progress", "text": text, "percent": percent})

            ok = self.brain.pull(name, progress)
            if ok:
                self.emit("download", {"phase": "done", "text": f"{name} is ready."})
                self.emit("offer", None)
                self._say_and_emit(f"{name} is ready. Ask me anything.", "model")
            else:
                self.emit("download", {"phase": "failed", "text": "The download did not finish. Check your internet and try again."})

        threading.Thread(target=work, daemon=True).start()
        return True

    def set_muted(self, muted):
        self.speaker.set_muted(muted)
        self.emit("info", self.status())

    def stop_all(self):
        self.speaker.stop()
        self.set_state("idle")

    def shutdown(self):
        self.always_listen = False
        self.speaker.stop()
