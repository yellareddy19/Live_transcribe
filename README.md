# Live Transcribe — floating live-caption box

A small always-on-top caption window for Windows that shows a **live transcript of
whatever your computer is playing** (Zoom, Teams, Meet, YouTube…) or of your
microphone, using [AssemblyAI](https://www.assemblyai.com/) real-time streaming.
Important technical words are **bolded in light blue** as they appear.

Built for technical interviews and meetings: the speech model is primed with a
topic prompt and up to 100 key terms so product names, acronyms and model names
(LangGraph, vLLM, QLoRA, Llama-3.1-8B, KEDA…) come out spelled correctly.

## Features

- **Floating box** — no title bar, always on top, drag the top bar to move,
  **resize from any edge or corner**, sharp text on high-DPI screens.
- **Live words** — confirmed words in white, the word still being spoken in grey.
- **Smooth auto-scroll** — keeps 2 empty lines under the newest text and moves up
  one line at a time. Scroll back with the mouse wheel or touchpad; scrolling fully
  down stops with the newest line on line 5 (any box size).
- **Keyword bolding (local, real time)**
  - Words from a highlight list (~300 terms) are bolded the moment they appear,
    including multi-word terms (`Llama 3.1 8B`, `reciprocal rank fusion`).
  - When each sentence finishes, **spaCy** (offline) bolds other important words:
    companies, products, people, places, acronyms, CamelCase and letter+digit
    tokens (`GPT-5`, `p99`, `SLOs`). Filler and common words are never bolded.
  - Bolding is styling only — it never delays or changes the transcript.
- **Pause breaks** — after 8 s with no speech, the next words start on a new
  paragraph so a new speaker is easy to spot.
- **Two colour themes** — dark (white text) or light (black text on see-through white).
- **Accuracy tuning** — topic prompt + 100 key terms sent to AssemblyAI, checked
  against the API limits at start-up.

## Requirements

- Windows 10/11 (computer-audio capture uses WASAPI loopback via PyAudioWPatch)
- Python 3.13 (3.12 also works)
- An AssemblyAI API key

## Setup

```powershell
git clone https://github.com/yellareddy19/Live_transcribe.git
cd Live_transcribe
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and put your key after the `=` sign (no quotes, no spaces):

```
ASSEMBLYAI_API_KEY=your_key_here
```

`.env` is listed in `.gitignore`, so the key is never committed.

## Run

- Double-click **`run_box.bat`**, or
- `python live_box.py` from any terminal — if a `.venv` exists in the folder, the
  script restarts itself with it automatically (so spaCy is always available).

The status in the top-left turns **● Live** (green) once connected. If it shows a
⚠ message, that is the error from AssemblyAI or the audio device.

`live_sdk.py` can also be run on its own for a plain terminal transcript.

## Controls

| Control | Action |
|---|---|
| Drag the top bar | Move the box |
| Drag any edge / corner | Resize |
| Mouse wheel / touchpad | Scroll back through the transcript |
| `End` or **⤓ Live** | Jump back to the live text (also automatic after 20 s) |
| **A-** / **A+** | Text size |
| **◐** | See-through on/off |
| **🎨** | Dark / light theme |
| **⏸** / **▶** | Pause / resume transcription |
| **🗑** | Clear the text |
| **✕** or `Esc` | Close |

## Settings (`live_sdk.py`, "EDIT BEFORE EACH MEETING" section)

| Setting | What it does |
|---|---|
| `TOPIC_PROMPT` | One short paragraph describing the conversation (sent to AssemblyAI) |
| `KEY_TERMS` | Up to **100** terms, each ≤ **50** characters, no duplicates (sent to AssemblyAI; checked at start-up) |
| `MASTER_TERMS` + `EXTRA_HIGHLIGHT_TERMS` | `HIGHLIGHT_TERMS` — unlimited list used **only** for bolding, never sent anywhere |
| `BOLD_KNOWN_TERMS` | Bold highlight-list words as they appear (`True`/`False`) |
| `BOLD_SPACY` | Let spaCy bold other important words after each sentence |
| `BOLD_STYLE` | `"blue"` (light-blue bold) or `"plain"` (bold, same colour) |
| `HIGHLIGHT_COLOR` | Optional custom colour for bold words, e.g. `"#FFD54F"` |
| `THEME` | `"dark"` or `"light"` |
| `PAUSE_GAP_SECONDS` / `PAUSE_LINE_BREAKS` | Silence length that starts a new paragraph (8 s) and how many line breaks (2; `0` = off) |
| `SPEECH_MODEL`, `MODE` | AssemblyAI streaming model and latency/accuracy mode |
| `SHOW_LIVE_WORD` | Show the word being spoken in grey |
| `AUDIO_SOURCE` | `"computer"` (what you hear) or `"mic"` |

## Privacy

- Audio goes **only** to AssemblyAI. That is the only network connection the box makes.
- spaCy runs fully offline on your computer.
- The API key lives in `.env` (git-ignored) and is never printed.

## Tests

The tests run offline (no audio, no AssemblyAI, network calls blocked) and
simulate words arriving one at a time:

```powershell
.venv\Scripts\python.exe test_bolding.py              # bolding, spaCy on
.venv\Scripts\python.exe test_bolding.py --no-spacy   # box still works without spaCy
.venv\Scripts\python.exe test_scroll_pause.py         # scrolling, wheel/touchpad, pause breaks
```

## Project structure

```
live_box.py          floating caption window (UI, scrolling, bolding, themes)
live_sdk.py          settings, key terms, .env loader, audio capture, AssemblyAI helpers
highlighter.py       term matcher + spaCy background worker (no UI code)
test_bolding.py      bolding tests
test_scroll_pause.py scrolling and pause-break tests
requirements.txt     dependencies (incl. the en_core_web_sm model)
run_box.bat          double-click launcher
.env.example         template for your API key
CLAUDE.md            notes for AI coding assistants
.claude/skills/      project skill for re-tuning terms for a new interview
```

## Troubleshooting

| Message | Fix |
|---|---|
| `spaCy bolding is off (...)` | Run with the project `.venv` (`run_box.bat`) or `pip install -r requirements.txt` |
| `No AssemblyAI key found` | Put the key in `.env` (see Setup) |
| `KEY_TERMS in live_sdk.py is not valid` | Fix the listed problems: max 100 terms, 50 characters each, no duplicates |
| `Could not find a loopback device` | Check your default playback device; run `python -m pyaudiowpatch` to list devices, or set `AUDIO_SOURCE = "mic"` |
