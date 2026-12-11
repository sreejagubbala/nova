"""Microphone input for Nova.

Adaptive noise floor, energy based voice activity detection and
faster-whisper transcription. The model loads in the background so the
window opens instantly.
"""

import os
import threading
import time

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
CHUNK = 0.1             # seconds per read
SILENCE_LIMIT = 0.9     # seconds of silence that ends a recording
START_TIMEOUT = 8.0     # give up if nobody speaks within this time
MAX_SECONDS = 15.0      # hard limit for one utterance
THRESHOLD = 0.014       # fallback level when calibration fails
WAKE = "hey nova"
LOW_MEMORY_GB = 1.6     # below this, use the smallest speech model

_model = None
_model_lock = threading.Lock()
_model_ready = threading.Event()
_model_started = False
_model_error = None


# ---------------------------------------------------------------- model
def _free_gb():
    try:
        import psutil

        return psutil.virtual_memory().available / 1e9
    except Exception:                             # noqa: BLE001
        return 2.0


def _cached(name):
    """True when this speech model is already on disk, so no download is needed."""
    try:
        from huggingface_hub.constants import HF_HUB_CACHE

        return os.path.isdir(
            os.path.join(HF_HUB_CACHE, f"models--Systran--faster-whisper-{name}")
        )
    except Exception:                             # noqa: BLE001
        return False


def _pick_name():
    """Small model when memory is tight, the better one when there is room.

    A model is only chosen when it is already on disk, so Nova never starts
    a download on its own.
    """
    if _free_gb() < LOW_MEMORY_GB and _cached("tiny.en"):
        return "tiny.en"
    return "base.en"


def _load_model():
    global _model, _model_error
    try:
        from faster_whisper import WhisperModel
        _model = WhisperModel(
            _pick_name(), device="cpu", compute_type="int8", cpu_threads=2
        )
    except Exception as exc:                      # noqa: BLE001
        _model_error = exc
    finally:
        _model_ready.set()


def ensure_loading():
    """Load the speech model now, in the background. Never blocks."""
    global _model_started
    if _model_ready.is_set() or _model_started:
        return False
    _model_started = True
    threading.Thread(target=_load_model, daemon=True).start()
    return True


def loaded():
    return _model_ready.is_set()


def preload():
    """Kept for old callers. Nova now loads the model only when you speak."""
    return ensure_loading()


def model_ready(timeout=40):
    ensure_loading()
    return _model_ready.wait(timeout)


# ---------------------------------------------------------------- audio

def _rms(x):
    return float(np.sqrt(np.mean(np.square(x)))) if len(x) else 0.0


def _noise_floor(seconds=0.5):
    """Measure the room so quiet rooms still trigger and noisy ones don't."""
    try:
        chunk = int(SAMPLE_RATE * CHUNK)
        levels = []
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as stream:
            for _ in range(int(seconds / CHUNK)):
                data, _ = stream.read(chunk)
                levels.append(_rms(data[:, 0]))
        ambient = float(np.median(levels)) if levels else THRESHOLD
        return max(THRESHOLD, ambient * 2.4)
    except Exception:                             # noqa: BLE001
        return THRESHOLD


def record_until_silence(on_level=None, max_seconds=MAX_SECONDS, threshold=None,
                         start_timeout=START_TIMEOUT, should_stop=None):
    """Wait for speech, then record until the speaker stops talking."""
    threshold = threshold or THRESHOLD
    frames, started, silent_chunks = [], False, 0
    chunk_size = int(SAMPLE_RATE * CHUNK)
    started_at = time.time()

    try:
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as stream:
            while True:
                if should_stop and should_stop():
                    return None
                data, _ = stream.read(chunk_size)
                data = data[:, 0]
                level = _rms(data)
                if on_level:
                    on_level(level)

                if not started:
                    if level > threshold:
                        started, silent_chunks = True, 0
                        frames.append(data)
                    elif time.time() - started_at > start_timeout:
                        return None
                    continue

                frames.append(data)
                if level <= threshold:
                    silent_chunks += 1
                    if silent_chunks * CHUNK >= SILENCE_LIMIT:
                        break
                else:
                    silent_chunks = 0

                if len(frames) * CHUNK >= max_seconds:
                    break
    except sd.PortAudioError as exc:
        raise RuntimeError(f"Microphone problem: {exc}") from exc

    if not frames:
        return None
    audio = np.concatenate(frames)
    return np.append(audio, np.zeros(int(SAMPLE_RATE * 0.15), dtype=audio.dtype))


def transcribe(audio):
    if audio is None:
        return ""
    if _model is None and not model_ready(60):
        return ""
    if _model is None:
        raise RuntimeError(f"Speech model failed to load: {_model_error}")
    with _model_lock:
        segments, _ = _model.transcribe(audio, language="en", vad_filter=True, beam_size=1)
        return " ".join(s.text for s in segments).strip()


def listen(on_level=None, start_timeout=START_TIMEOUT, should_stop=None):
    audio = record_until_silence(on_level, start_timeout=start_timeout, should_stop=should_stop)
    return transcribe(audio)


def listen_for_wake_word(phrase=WAKE, on_level=None):
    """Block until the wake phrase is heard. Returns the rest of the sentence."""
    while True:
        text = listen(on_level).lower().strip(" ,.")
        if not text:
            continue
        if phrase in text:
            return text.split(phrase, 1)[1].strip(" ,.")
        for word in ("nova", "hey nova", "hi nova"):
            if text.startswith(word):
                return text[len(word):].strip(" ,.")


if __name__ == "__main__":
    print("Say something...")
    while True:
        print("Heard:", listen())
