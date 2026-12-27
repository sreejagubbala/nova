# Nova

A local voice assistant for Windows. Speech in with faster-whisper, answers
from a local Ollama model, speech out with the Windows voice. Nothing leaves
your computer except web searches and the weather.

## Setup

Requirements: Windows 11, Python 3.12 and [Ollama](https://ollama.com).

```bash
python -m venv venv
venv\Scriptsctivate
pip install -r requirements.txt
```

Install at least one Ollama model (`ollama pull qwen2.5:0.5b`).

## Run

```bash
venv/Scripts/python.exe main.py
```

Ollama must be running with at least one model (`ollama list`).

### Models and memory

Nova reads the free memory and only loads a model that fits, taking about 70
percent of what is free. It uses the largest model that fits.

When no installed model fits, Nova offers to download a small one (Qwen 0.5B or
Llama 3.2 1B) with a Download button under the orb. You can also do it yourself:

```bash
ollama pull qwen2.5:0.5b
```

Skills such as time, volume, screenshots and system status always work, even
when no model can start.

## Memory

Nova starts with very little memory. It loads the speech model only when you
first click the orb, and it loads its voice only when it first speaks. The wake
word needs the speech model in memory, so Nova turns the wake word on only when
more than about 1.1 GB is free. Otherwise it stays off — press the mic button
to turn it on.

## Controls

| Action | How |
| --- | --- |
| Talk | Click the orb, press the round button, or `Ctrl + Alt + N` |
| Type | Use the box under the conversation |
| Wake word | On by default: say "Hey Nova". Turn it off with the mic icon |
| Mute voice | Speaker icon in the title bar |
| Show only the orb, or the full dashboard | Right-click the orb for the full view, square icon to go back |
| Interrupt | `Esc` |
| Forget the chat | "Clear" or say "reset" |

## What it can do

- Open apps (Chrome, Edge, VS Code, Spotify, Word, Settings, Terminal…)
- Open websites, search Google or YouTube
- Volume up, down, set a level, mute, unmute
- Screen brightness up, down, set a level
- Play, pause, next and previous track
- Take a screenshot (saved to `Pictures/Nova`)
- Report CPU, memory, battery, disk and uptime
- Write notes, read notes, clear notes (`data/notes.txt`)
- Copy to the clipboard, read the clipboard
- Check the weather
- Lock the computer
- Answer any other question with the local model

## Layout

```
main.py              window and the bridge between page and Python
core/listener.py     microphone, voice detection, transcription
core/brain.py        local model chat with streaming
core/speaker.py      offline text to speech
core/skills.py       the Windows actions
core/assistant.py    ties everything together
ui/                  the window: HTML, CSS, JS
```
