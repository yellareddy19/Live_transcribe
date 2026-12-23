# Lockline Live — floating live-caption box

A small always-on-top caption window for Windows that shows a **live transcript of
whatever your computer is playing** (Zoom, Teams, Meet, YouTube…) or of your
microphone, using [AssemblyAI](https://www.assemblyai.com/) real-time streaming.
Important technical words are **bolded in light blue** as they appear.

Built for technical interviews and meetings: the speech model is primed with a
topic prompt and up to 100 key terms so product names, acronyms and model names
(LangGraph, vLLM, QLoRA, Llama-3.1-8B, KEDA…) come out spelled correctly.

## Download (Windows)

1. Download **`LocklineLive-Setup.exe`** from the
   [latest release](https://github.com/yellareddy19/Live_transcribe/releases/latest)
   and run it. If Windows shows *"Windows protected your PC"*, click
   **More info → Run anyway**: the app isn't code-signed. It installs for your user
   only, with no admin rights needed.
2. Create an account at [assemblyai.com](https://www.assemblyai.com/) and copy your
   **API key** from the dashboard. Everyone uses their **own** key, and usage is billed to
   that account.
3. Open **Lockline Live** from the Start menu.
   - Paste the key and press **Test** (✓).
   - Press **Copy ChatGPT prompt**, paste it into ChatGPT or Claude, and fill in your
     meeting.
   - Paste the 4 blocks it returns into the boxes with the same names, then press **Start**.

The app runs on Windows 10/11 (64-bit). It captures whatever plays through your speakers
or headphones (Zoom, Teams, Meet…), or your microphone.

**Upgrading:** run the new `LocklineLive-Setup.exe` over the old version. Your profiles
and saved key are kept.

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
- **Read-along (optional)** — tick *Read-along* and read the transcript aloud (you can
  be muted in Zoom): a **yellow highlight** follows the word you're on. A second
  AssemblyAI session listens to your microphone; side comments are ignored, skipping
  ahead or re-reading is followed once 2–3 words match, and the speaker's own voice
  coming back through your speakers is filtered out. It also follows the grey (not yet
  final) words, so long speech without pauses works. Choose the **Microphone**
  (e.g. the laptop's built-in mic) on the setup screen; a normal speaking voice is enough.
- **Pause breaks** — after 8 s with no speech, the next words start on a new
  paragraph so a new speaker is easy to spot.
- **Two colour themes** — dark (white text) or light (black text on see-through white).
- **Accuracy tuning** — topic prompt + 100 key terms sent to AssemblyAI, checked
  against the API limits at start-up.

## Lockline Live desktop app

Install **`LocklineLive-Setup.exe`**. It's a per-user install with no admin rights needed, and it adds Start-menu and desktop shortcuts and an uninstaller. Then open **Lockline Live**.

1. Enter your **AssemblyAI API key** and press **Test**, which should show ✓ Key works. The key is stored in Windows Credential Manager and never written to a file.
2. Pick the **Speech model**:
   - `assemblyai-stt-3-7-realtime-agent` (recommended)
   - `assemblyai-stt-3-7-realtime` (meetings, cheaper)
3. Pick the **Mode** (`max_accuracy`, `balanced` or `min_latency`), the **Audio source** (computer or mic) and the **Theme** (dark or light). Optionally tick **Read-along** and pick its **Microphone** (see below).
4. Press **Copy ChatGPT prompt** and paste it into ChatGPT or Claude. Fill in the *MY INPUT* part with the purpose, topic, tech stack and an optional job description.
5. ChatGPT answers with 4 code blocks. Paste each block into the box with the same name:
   - `TOPIC_PROMPT`
   - `KEY_TERMS` (90–100 terms, sent to AssemblyAI)
   - `MASTER_TERMS` (bold only)
   - `EXTRA_HIGHLIGHT_TERMS` (bold only)
6. Press **Start**. Any problems are listed under the box they belong to, for example more than 100 key terms or a term over 50 characters. The caption box then opens.

The paste boxes are forgiving. Bullets, numbering, quotes, markdown, smart quotes and dashes, code fences and headings are cleaned up automatically, and duplicates in the bold-only boxes are removed.

**Profiles** keep everything except the key, so you can save one per meeting, such as "Backend interview", with **Save as…**. They're stored in `%APPDATA%\Lockline Live\profiles`. The **⚙** button in the caption box returns to the setup screen. The reusable prompt is also in [`chatgpt_prompt.md`](chatgpt_prompt.md).

### Read-along (yellow highlight)

Read-along shows which word of the captions you are reading aloud: a **yellow
highlight** sits on that word and moves with you.

1. On the setup screen, tick **Read-along** and choose the **Microphone**, for example
   *Microphone Array (…)* (the laptop's built-in mic) or your headset. *Windows default
   microphone* uses whatever Windows has selected.
2. Press **Start**. **🎤 Read-along** in green appears under the box once it's listening.
3. Read the captions aloud in a normal voice. You can be muted in Zoom; read-along uses
   its own connection to the microphone.

How it behaves:

- The yellow appears after about 3 words and trails your voice by about 1 second.
- It follows both the white (final) and the grey (still being spoken) words.
- It only marks words that are **in the caption box**. Talking about something else
  ("uh", "you know", your own sentences) leaves the yellow where it was.
- **Skipping ahead** (up to ~400 words) is followed after 2–3 matching words.
  **Going back** to re-read needs 3 matching words, or 4 if it's far back.
- A word must be on screen for 1.5 s before it can turn yellow. That stops the
  speaker's voice coming out of your speakers from being mistaken for yours.
- Keep the speaker volume low (or use headphones) so the mic hears mostly you.
- Read-along opens a **second AssemblyAI session**, so streaming time is billed
  twice while it's on. Untick it when you don't need it.

### Build the app and installer

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-build.txt
winget install JRSoftware.InnoSetup          # once
powershell -ExecutionPolicy Bypass -File build\build.ps1
```

The build produces two things:
- `dist\Lockline Live\LocklineLive.exe`, the portable app folder with spaCy bundled
- `dist\LocklineLive-Setup.exe`, the installer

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

## Run from source

- Double-click **`run_app.bat`** (Lockline Live app with the setup screen), or
- double-click **`run_box.bat`** (caption box only, settings from `live_sdk.py` + `.env`), or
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
| `READ_ALONG` | Yellow highlight on the word you read aloud (`True`/`False`) |
| `MIC_DEVICE` | Microphone name (or part of it) for read-along and `"mic"` captions; `""` = Windows default |

## Privacy

- Audio goes **only** to AssemblyAI. That is the only network connection the box makes.
  With read-along on, your microphone audio also goes to AssemblyAI (a second session);
  its words are only used to move the highlight and are never shown or saved.
- spaCy runs fully offline on your computer.
- The API key is kept in Windows Credential Manager (app) or `.env` (git-ignored, source use), never in profiles, and never printed.
- The ChatGPT prompt is copied by you; the app itself never calls ChatGPT or any other AI service.

## Tests

The tests run offline (no audio, no AssemblyAI, network calls blocked) and
simulate words arriving one at a time:

```powershell
.venv\Scripts\python.exe test_bolding.py              # bolding, spaCy on
.venv\Scripts\python.exe test_bolding.py --no-spacy   # box still works without spaCy
.venv\Scripts\python.exe test_scroll_pause.py         # scrolling, wheel/touchpad, pause breaks
.venv\Scripts\python.exe test_app.py                 # app: paste parser, validation, profiles, setup screen, ⚙
.venv\Scripts\python.exe test_read_along.py          # read-along tracker, yellow highlight, microphone choice
.venv\Scripts\python.exe test_audio.py              # audio conversion (anti-alias filter), new-word picking
```

## Project structure

```
app.py               Lockline Live entry point: setup screen -> caption box -> ⚙ -> setup
setup_window.py      setup screen (key, profile, model, mode, audio, theme, 4 paste boxes)
profiles.py          paste parser, validation, settings, profiles, key storage (no UI code)
chatgpt_prompt.md    reusable ChatGPT prompt (also behind the "Copy ChatGPT prompt" button)
build/               PyInstaller spec, Inno Setup script, build.ps1, icon generator
assets/lockline.ico  app icon
test_app.py          app tests
run_app.bat          double-click launcher for the app (from source)
reading_tracker.py   read-along: matches what you say to the transcript (no UI code)
test_read_along.py   read-along tests
test_audio.py        audio conversion + word-picking tests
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
| `No AssemblyAI key found` | Put the key in `.env` (see Setup) — only for `live_box.py` / `live_sdk.py`; the app asks for it |
| App: `✗ Key was rejected` | Copy the key again from the AssemblyAI dashboard and press **Test** |
| `⏳ AssemblyAI busy – retrying` | Too many sessions were opened in a short time (e.g. quick restarts). It retries by itself; nothing to do |
| `⏳ Audio device busy – retrying` | Windows briefly refused the sound device. It retries by itself |
| `🎤 ⚠ …` under the box | Read-along's microphone or session failed. The captions keep working; check the **Microphone** choice |
| Yellow doesn't appear | Make sure **🎤 Read-along** is green and that you read words that are **in** the box; give it about 3 words |
| App: anything else | See `%APPDATA%\\Lockline Live\\lockline.log` |
| `KEY_TERMS in live_sdk.py is not valid` | Fix the listed problems: max 100 terms, 50 characters each, no duplicates |
| `Could not find a loopback device` | Check your default playback device; run `python -m pyaudiowpatch` to list devices, or set `AUDIO_SOURCE = "mic"` |
