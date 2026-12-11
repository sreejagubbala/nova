"""Nova's thinking: a local Ollama model, streamed back word by word.

Nova only loads a model that fits in the free memory of this computer. If
none fits, it suggests a small download instead of failing.
"""

import re

SYSTEM_PROMPT = (
    "You are Nova, a friendly Windows desktop voice assistant. "
    "Your answers are read out loud, so reply in one to three short spoken sentences. "
    "Never use markdown, bullet points, code blocks or emoji. "
    "Be warm, direct and a little witty. Use plain words. "
    "If the user asks for something a voice assistant on their PC could do, "
    "answer briefly and say they can ask you to do it."
)

# Models Nova may offer to download, with the disk size used for the offer text.
SMALL_MODELS = [
    {"model": "qwen2.5:0.5b", "need_gb": 0.8, "label": "Qwen 0.5B · 0.4 GB"},
    {"model": "llama3.2:1b", "need_gb": 1.9, "label": "Llama 3.2 1B · 1.3 GB"},
]
ALLOWED_DOWNLOADS = {m["model"] for m in SMALL_MODELS}

THINK_BLOCK = re.compile(r"<think(?:ing)?>.*?</think(?:ing)?>", re.S | re.I)
MAX_TURNS = 10
MEMORY_SHARE = 0.7        # only use this part of the free memory
OVERHEAD_GB = 0.45        # room for the runtime itself


def free_gb():
    try:
        import psutil

        return psutil.virtual_memory().available / 1e9
    except Exception:                              # noqa: BLE001
        return 4.0


class Brain:
    def __init__(self, model=None):
        self.client = None
        self.model = None
        self.preferred = model
        self.history = []
        self.error = None
        self.offer = None           # a small model Nova can download
        self._broken = False        # the chosen model could not start
        self._connect()

    # ------------------------------------------------------------ connect
    def _connect(self):
        try:
            import ollama

            self.client = ollama
            models = ollama.list().get("models", [])
            self.model = self._fit(models)
            self.error = None if self.model else "No model fits the free memory"
            self.offer = None if self.model else self._pick_offer()
        except Exception as exc:                   # noqa: BLE001
            self.client = None
            self.model = None
            self.error = str(exc)
            self.offer = None

    def _fit(self, models):
        """The largest installed model that fits in the free memory."""
        if self.preferred:
            for entry in models:
                if (entry.get("model") or entry.get("name")) == self.preferred:
                    return self.preferred
        usable = free_gb() * MEMORY_SHARE
        best = None
        for entry in sorted(models, key=lambda m: m.get("size", 0)):
            name = entry.get("model") or entry.get("name")
            size_gb = (entry.get("size") or 0) / 1e9
            if not name or not size_gb:
                continue
            if size_gb * 1.15 + OVERHEAD_GB <= usable:
                best = name
        return best

    def _pick_offer(self):
        """The smallest useful model that fits what is free right now."""
        usable = free_gb() * MEMORY_SHARE
        for entry in SMALL_MODELS:
            if entry["need_gb"] <= usable:
                return dict(entry)
        return dict(SMALL_MODELS[0])

    def refresh(self):
        self._broken = False
        self._connect()
        return self.model

    def available_models(self):
        if not self.client:
            return []
        try:
            return [m.get("model") or m.get("name") for m in self.client.list().get("models", [])]
        except Exception:                          # noqa: BLE001
            return []

    # ------------------------------------------------------------- memory
    def reset(self):
        self.history.clear()

    # ----------------------------------------------------------- download
    def pull(self, name, on_progress=None):
        """Download a model, reporting progress as (text, percent)."""
        if name not in ALLOWED_DOWNLOADS:
            return False
        if not self.client:
            self._connect()
        if not self.client:
            return False
        try:
            for part in self.client.pull(name, stream=True):
                status = part.get("status") or ""
                done = part.get("completed") or 0
                total = part.get("total") or 0
                percent = int(done * 100 / total) if total else None
                if on_progress:
                    on_progress(status, percent)
            self._broken = False
            self.history.clear()
            self._connect()
            return bool(self.model)
        except Exception as exc:                   # noqa: BLE001
            self.error = str(exc)
            return False

    # -------------------------------------------------------------- reply
    def stream(self, text, on_token=None, on_sentence=None, on_error=None):
        """Yield the answer as it arrives; return the full text."""
        if self._broken or not self.model:
            self.refresh()
        if not self.client or not self.model:
            message = (
                "I do not have a model that fits the free memory. "
                "Download a small model, or close some apps and ask again."
            )
            if on_error:
                on_error(message)
            if on_sentence:
                on_sentence(message)
            return message

        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        messages += self.history[-MAX_TURNS:]
        messages.append({"role": "user", "content": text})

        pieces, spoken, buffer = [], [], ""
        try:
            stream = self.client.chat(
                model=self.model,
                messages=messages,
                stream=True,
                think=False,
                options={"temperature": 0.6, "num_predict": 220, "repeat_penalty": 1.1, "num_ctx": 4096},
            )
            for part in stream:
                message = part.get("message") or {}
                if message.get("thinking"):
                    continue
                token = message.get("content") or ""
                if not token:
                    continue
                pieces.append(token)
                if on_token:
                    on_token(token)
                buffer += token
                if re.search(r"[.!?](?:\s|$)", buffer) and len(buffer) > 25:
                    ready, buffer = self._split_sentences(buffer)
                    for sentence in ready:
                        if sentence and on_sentence:
                            on_sentence(sentence)
                        spoken.append(sentence)
        except Exception as exc:                   # noqa: BLE001
            self.error = str(exc)
            lowered = str(exc).lower()
            if "out-of-memory" in lowered or "allocate buffer" in lowered or "llama-server" in lowered:
                self._broken = True
                self.offer = self._pick_offer()
            answer = self._fallback(text) or self._friendly_error(exc)
            if on_error:
                on_error(answer)
            if on_sentence and not spoken:
                on_sentence(answer)
            return answer

        answer = THINK_BLOCK.sub("", "".join(pieces)).strip()
        answer = answer or "I do not have an answer for that yet."
        if buffer.strip() and on_sentence:
            on_sentence(buffer.strip())

        self.history.append({"role": "user", "content": text})
        self.history.append({"role": "assistant", "content": answer})
        self.history = self.history[-MAX_TURNS:]
        return answer

    # ------------------------------------------------------------ offline
    def _friendly_error(self, exc):
        text = str(exc).lower()
        if "out-of-memory" in text or "allocate buffer" in text or "llama-server" in text:
            return (
                "My model needs more free memory than this computer has right now. "
                "Close a few apps, or download the small model I suggested."
            )
        if "connect" in text or "refused" in text:
            return "I cannot reach Ollama. Start the Ollama app, then ask me again."
        return "My local model had a problem. Please try that again."

    @staticmethod
    def _fallback(text):
        """Small built-in answers so Nova still feels alive without the model."""
        q = text.lower().strip(" .?!")
        if q in ("hello", "hi", "hey", "hey nova", "hello nova", "good morning", "good evening"):
            return "Hello. I am Nova, your local assistant. Ask me to open an app, change the volume, or check your system."
        if q in ("thanks", "thank you", "thanks nova", "ty"):
            return "Any time."
        if "your name" in q or q in ("who are you", "what are you", "introduce yourself"):
            return "I am Nova. I run on this computer, I listen, and I can control it for you."
        if "how are you" in q:
            return "Running well. All systems are quiet and ready."
        if "joke" in q:
            return "A robot walks into a bar and orders a screwdriver. The bartender says, you are holding one."
        if q in ("goodbye", "bye", "good night"):
            return "Goodbye. I will be here when you need me."
        return None

    @staticmethod
    def _split_sentences(text):
        parts = re.split(r"(?<=[.!?])\s+", text)
        if len(parts) <= 1:
            return [], text
        return [p.strip() for p in parts[:-1] if p.strip()], parts[-1]
