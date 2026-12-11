"""Everything Nova can actually do to the computer.

`try_run` checks a sentence against a list of intents and returns
{"name": ..., "say": ...} when one matches, or None so the language model
can answer instead. Every action is wrapped so a failure becomes a spoken
sentence instead of a crash.
"""

import datetime as dt
import os
import re
import subprocess
import webbrowser

APP_ALIASES = {
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "browser": "msedge",
    "notepad": "notepad",
    "calculator": "calc",
    "calc": "calc",
    "paint": "mspaint",
    "settings": "ms-settings:",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "files": "explorer.exe",
    "task manager": "taskmgr",
    "terminal": "wt",
    "command prompt": "cmd",
    "cmd": "cmd",
    "vs code": "code",
    "vscode": "code",
    "code": "code",
    "spotify": "spotify:",
    "whatsapp": "whatsapp:",
    "word": "winword",
    "excel": "excel",
    "powerpoint": "powerpnt",
    "camera": "microsoft.windows.camera:",
    "photos": "ms-photos:",
    "clock": "ms-clock:",
    "store": "ms-windows-store:",
    "mail": "outlookmail:",
    "calendar": "outlookcal:",
    "youtube": "https://youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "google": "https://google.com",
}

SITE_ALIASES = {
    "youtube": "https://youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "google": "https://google.com",
    "chatgpt": "https://chatgpt.com",
    "instagram": "https://instagram.com",
    "linkedin": "https://linkedin.com",
    "whatsapp web": "https://web.whatsapp.com",
    "stack overflow": "https://stackoverflow.com",
    "maps": "https://maps.google.com",
}

NOTES_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "notes.txt")


def _result(name, say, **extra):
    data = {"name": name, "say": say}
    data.update(extra)
    return data


# ---------------------------------------------------------------- helpers
def _launch(target):
    subprocess.Popen(f'start "" "{target}"', shell=True)


def _volume_api():
    from ctypes import POINTER, cast

    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    speakers = AudioUtilities.GetSpeakers()
    interface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))


def _press(*keys):
    import pyautogui

    for key in keys:
        pyautogui.press(key)


def _notes_path():
    os.makedirs(os.path.dirname(NOTES_PATH), exist_ok=True)
    return NOTES_PATH


# ---------------------------------------------------------------- skills
def _time(_text, _app):
    now = dt.datetime.now()
    return _result("time", f"It is {now.strftime('%I:%M %p').lstrip('0')} on {now.strftime('%A, %d %B')}.")


def _open_app(text, _app):
    match = re.search(r"\b(?:open|launch|start|run)\s+(?:up\s+)?(.+)$", text)
    if not match:
        return None
    target = match.group(1).strip(" .?!")
    target = re.sub(r"^(the|my)\s+", "", target)

    for name, command in sorted(APP_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(name)}\b", target):
            try:
                _launch(command)
                return _result("open_app", f"Opening {name}.", app=name)
            except Exception as exc:               # noqa: BLE001
                return _result("open_app", f"I could not open {name}: {exc}")

    if re.match(r"^[a-z0-9 .\-]+$", target):
        try:
            _launch(target)
            return _result("open_app", f"Trying to open {target}.", app=target)
        except Exception:                          # noqa: BLE001
            return None
    return None


def _volume(text, _app):
    if re.search(r"\b(unmute|un-mute)\b", text):
        try:
            _volume_api().SetMute(0, None)
            return _result("volume", "Sound is back on.")
        except Exception:                          # noqa: BLE001
            return _result("volume", "I could not reach the volume control.")
    if re.search(r"\bmute\b", text):
        try:
            _volume_api().SetMute(1, None)
            return _result("volume", "Muted.")
        except Exception:                          # noqa: BLE001
            return _result("volume", "I could not mute the sound.")

    set_match = re.search(r"(?:set\s+)?volume\s+(?:to\s+)?(\d{1,3})", text)
    if set_match:
        value = max(0, min(100, int(set_match.group(1))))
        try:
            _volume_api().SetMasterVolumeLevelScalar(value / 100.0, None)
            return _result("volume", f"Volume set to {value} percent.")
        except Exception:                          # noqa: BLE001
            return _result("volume", "I could not change the volume.")

    steps = 5
    step_match = re.search(r"(up|down|louder|quieter)\s*(?:by\s*)?(\d+)?", text)
    if step_match and step_match.group(2):
        steps = max(1, min(50, int(step_match.group(2))))
    up = re.search(r"\b(up|raise|increase|louder|turn up)\b", text) is not None
    down = re.search(r"\b(down|lower|decrease|quieter|turn down)\b", text) is not None
    if not (up or down):
        return None
    try:
        api = _volume_api()
        current = api.GetMasterVolumeLevelScalar()
        new = current + (steps / 100.0 if up else -steps / 100.0)
        new = max(0.0, min(1.0, new))
        api.SetMasterVolumeLevelScalar(new, None)
        return _result("volume", f"Volume at {round(new * 100)} percent.")
    except Exception:                              # noqa: BLE001
        try:
            _press("volumeup" if up else "volumedown")
            return _result("volume", "Volume changed.")
        except Exception:                          # noqa: BLE001
            return _result("volume", "I could not change the volume.")


def _brightness(text, _app):
    import screen_brightness_control as sbc

    set_match = re.search(r"brightness\s+(?:to\s+)?(\d{1,3})", text)
    try:
        if set_match:
            value = max(0, min(100, int(set_match.group(1))))
            sbc.set_brightness(value)
            return _result("brightness", f"Brightness set to {value} percent.")
        level = sbc.get_brightness()
        level = level[0] if isinstance(level, list) else level
        up = re.search(r"\b(up|raise|increase|brighter)\b", text) is not None
        if not up and re.search(r"\b(down|lower|decrease|dimmer)\b", text):
            value = max(0, level - 10)
        else:
            value = min(100, level + 10)
        sbc.set_brightness(value)
        return _result("brightness", f"Brightness at {value} percent.")
    except Exception:                              # noqa: BLE001
        return _result("brightness", "This screen does not let me change the brightness.")


def _media(text, _app):
    if re.search(r"\b(pause|stop)\s+(the\s+)?(music|video|song|playback)\b", text) or re.search(
        r"\bplay\s*/\s*pause\b|\btoggle\s+(the\s+)?(music|playback)\b", text
    ):
        _press("playpause")
        return _result("media", "Done.")
    if re.search(r"\b(next|skip)\s+(track|song)\b|\bnext\s+(song|track)\b", text):
        _press("nexttrack")
        return _result("media", "Skipping.")
    if re.search(r"\b(previous|back)\s+(track|song)\b", text):
        _press("prevtrack")
        return _result("media", "Going back.")
    return None


def _system(text, _app):
    import psutil

    want_battery = "battery" in text
    want_disk = "disk" in text or "storage" in text or "drive" in text
    want_ram = "ram" in text or "memory" in text
    want_cpu = "cpu" in text or "processor" in text

    parts = []
    if want_battery:
        battery = psutil.sensors_battery()
        if battery is None:
            parts.append("No battery on this machine")
        else:
            state = "charging" if battery.power_plugged else "on battery"
            parts.append(f"Battery {round(battery.percent)} percent, {state}")
    if want_disk:
        usage = psutil.disk_usage(os.path.abspath(os.sep))
        parts.append(f"Disk {round(usage.percent)} percent full, {round(usage.free / 1e9)} gigabytes free")
    if want_ram:
        memory = psutil.virtual_memory()
        parts.append(f"Memory {round(memory.percent)} percent used, {round(memory.used / 1e9, 1)} of {round(memory.total / 1e9)} gigabytes")
    if want_cpu or not parts:
        cpu = psutil.cpu_percent(interval=0.4)
        parts.append(f"CPU at {round(cpu)} percent")
    try:
        parts.append("up for " + _uptime())
    except Exception:                              # noqa: BLE001
        pass
    return _result("system", ". ".join(parts) + ".")


def _uptime():
    import psutil

    seconds = int(dt.datetime.now().timestamp() - psutil.boot_time())
    hours, minutes = divmod(seconds // 60, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days} day{'s' if days != 1 else ''} and {hours} hours"
    return f"{hours} hours and {minutes} minutes"


def _search(text, _app):
    query = re.search(r"(?:search|google|look up|find)\s+(?:for\s+|on\s+google\s+(?:for\s+)?)?(.+)", text)
    youtube = "youtube" in text
    if youtube:
        query = re.search(r"youtube\s+(?:for\s+)?(.+)", text)
    if not query:
        return None
    term = query.group(1).strip(" .?!")
    if not term:
        return None
    if youtube:
        webbrowser.open(f"https://www.youtube.com/results?search_query={term.replace(' ', '+')}")
        return _result("search", f"Searching YouTube for {term}.")
    webbrowser.open(f"https://www.google.com/search?q={term.replace(' ', '+')}")
    return _result("search", f"Searching the web for {term}.")


def _open_site(text, _app):
    match = re.search(r"\b(?:open|go to|visit)\s+(?:the\s+)?([a-z0-9 .]+?)(?:\s+(?:website|site|page))?$", text)
    if not match:
        return None
    name = match.group(1).strip()
    if name in SITE_ALIASES:
        webbrowser.open(SITE_ALIASES[name])
        return _result("open_site", f"Opening {name}.")
    if "." in name and " " not in name:
        webbrowser.open("https://" + name if not name.startswith("http") else name)
        return _result("open_site", f"Opening {name}.")
    return None


def _screenshot(_text, _app):
    import pyautogui

    folder = os.path.join(os.path.expanduser("~"), "Pictures", "Nova")
    os.makedirs(folder, exist_ok=True)
    name = dt.datetime.now().strftime("nova_%Y-%m-%d_%H-%M-%S.png")
    path = os.path.join(folder, name)
    pyautogui.screenshot(path)
    return _result("screenshot", "Screenshot saved in your Pictures, Nova folder.", path=path)


def _lock(_text, _app):
    import ctypes

    ctypes.windll.user32.LockWorkStation()
    return _result("lock", "Locking the computer.")


def _clipboard(text, _app):
    import pyperclip

    copy = re.search(r"\bcopy\s+(?:this\s+)?(?:to\s+(?:the\s+)?clipboard\s*:?\s*)?(.+)", text)
    if copy and "clipboard" in text:
        value = copy.group(1).strip()
        pyperclip.copy(value)
        return _result("clipboard", "Copied.")
    if "clipboard" in text:
        try:
            value = pyperclip.paste().strip()
        except Exception:                          # noqa: BLE001
            value = ""
        if not value:
            return _result("clipboard", "Your clipboard is empty.")
        return _result("clipboard", "Your clipboard says: " + value[:400])
    return None


def _notes(text, _app):
    path = _notes_path()
    add = re.search(r"\b(?:note|remember)\s+(?:that\s+|down\s+)?(.+)", text)
    if add and "read" not in text:
        body = add.group(1).strip()
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"- [{dt.datetime.now():%d %b %H:%M}] {body}\n")
        return _result("notes", "Noted.")
    if re.search(r"\b(?:clear|delete|erase)\s+(?:my\s+)?notes\b", text):
        open(path, "w", encoding="utf-8").close()
        return _result("notes", "Your notes are erased.")
    if "note" in text:
        if not os.path.exists(path):
            return _result("notes", "You have no notes yet.")
        with open(path, encoding="utf-8") as handle:
            lines = [line.strip("- \n") for line in handle if line.strip()]
        if not lines:
            return _result("notes", "You have no notes yet.")
        return _result("notes", "Here are your notes. " + ". ".join(lines[-6:]))
    return None


def _weather(text, _app):
    import httpx

    match = re.search(r"weather\s+(?:in|at|for)\s+(.+)$", text)
    city = match.group(1).strip(" .?!") if match else ""
    place = city.replace(" ", "+")
    url = f"https://wttr.in/{place}?format=%l:+%c+%t,+feels+like+%f,+humidity+%h,+wind+%w"
    try:
        response = httpx.get(url, timeout=9)
        response.raise_for_status()
        report = response.text.strip()
        if not report or "<html" in report.lower():
            return _result("weather", "I could not read the weather right now.")
        return _result("weather", report.replace("+", " ") + ".")
    except Exception:                              # noqa: BLE001
        return _result("weather", "I need an internet connection to check the weather.")


def _help(_text, _app):
    return _result(
        "help",
        "I can open apps and websites, change volume and brightness, control music, "
        "take screenshots, report CPU, memory, battery and disk, write notes, read your clipboard, "
        "check the weather, search the web, and answer questions with a local model.",
    )


ROUTES = [
    (r"\b(what(?:'s| is) the time|what time is it|what(?:'s| is) the date|today'?s date|current time|tell me the time)\b", _time),
    (r"\bsystem (?:status|info|report|health)\b|^status$|\bhow(?:'s| is) my (?:pc|computer|laptop)\b|\bsystem check\b", _system),
    (r"\b(battery|cpu|memory|ram|disk|storage|drive)\b", _system),
    (r"\bscreenshot\b|\bcapture (?:the )?screen\b", _screenshot),
    (r"\block (?:the )?(?:computer|pc|screen|windows)\b", _lock),
    (r"\bvolume\b|\bmute\b|\bunmute\b|\bsound (?:up|down)\b", _volume),
    (r"\bbrightness\b|\bbrighter\b|\bdimmer\b", _brightness),
    (r"\b(pause|next|previous)\s+(?:the\s+)?(?:music|song|track|video)\b|\bskip (?:this|the) (?:song|track)\b", _media),
    (r"\b(?:search|google|look up)\b", _search),
    (r"\bweather\b", _weather),
    (r"\b(?:my )?notes?\b|\bremember (?:that )?", _notes),
    (r"\bclipboard\b", _clipboard),
    (r"\b(?:open|launch|start|run|go to|visit)\b", None),
    (r"\bhelp\b|\bwhat can you do\b|\bcommands\b", _help),
]


def try_run(text, app=None):
    sentence = " " + text.lower().strip() + " "
    for pattern, handler in ROUTES:
        if not re.search(pattern, sentence):
            continue
        if handler is None:                       # open: app first, then website
            for candidate in (_open_app, _open_site):
                try:
                    result = candidate(sentence.strip(), app)
                except Exception as exc:          # noqa: BLE001
                    result = _result("error", f"That did not work: {exc}")
                if result:
                    return result
            continue
        try:
            result = handler(sentence.strip(), app)
        except Exception as exc:                  # noqa: BLE001
            return _result("error", f"That did not work: {exc}")
        if result:
            return result
    return None
