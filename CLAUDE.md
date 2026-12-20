# CLAUDE.md

Notes for AI coding assistants working in this repo. See `README.md` for user docs.

## What this is

A Windows, Tkinter, always-on-top live-caption box. Audio (WASAPI loopback or mic)
streams to AssemblyAI real-time v3; transcript words are shown in a `tk.Text`
with keyword bolding done locally.

## Files

- `app.py` — **Lockline Live** entry point: `SetupWindow` → settings → `CaptionBox(settings,
  on_setup=…)`; ⚙ returns to setup. One Tk root at a time. `LOCKLINE_SELFTEST=<json path>`
  auto-presses Start and writes a report (used to verify builds).
- `setup_window.py` — setup screen (Tk). Key (+Test in a worker thread), profiles,
  model/mode/audio/theme dropdowns, 4 paste boxes with counters, inline errors.
- `profiles.py` — no Tk. `parse_terms`/`parse_prompt`, `validate`, `build_settings`
  (a namespace with live_sdk's attribute names), JSON profiles in
  `%APPDATA%\Lockline Live` (`LOCKLINE_DATA_DIR` overrides), key via `keyring`
  (`LOCKLINE_NO_KEYRING=1` disables), `check_api_key`. `MODELS[0]` (realtime-agent) is
  the recommended default.
- `chatgpt_prompt.md` — reusable prompt; bundled into the exe for the Copy button.
- `build/` — `lockline.spec` (PyInstaller, one-folder, windowed), `installer.iss`
  (Inno Setup, per-user), `build.ps1`, `make_icon.py`. Output in `dist/` (git-ignored).

- `live_box.py` — `CaptionBox(settings=None, on_setup=None)` reads every setting from
  `self.cfg` (app settings, or the `live_sdk` module when None). `CaptionBox`: window, resize handles, themes, scrolling, pause
  breaks, bolding glue. Re-launches itself with `.venv` Python when run as `__main__`.
- `live_sdk.py` — settings (EDIT BEFORE EACH MEETING block), `KEY_TERMS` +
  `check_key_terms()`, `HIGHLIGHT_TERMS`, `.env` loader, audio generators,
  `split_words()` / `_get()` helpers, and a standalone terminal transcriber.
- `highlighter.py` — `TermMatcher` (pure Python phrase matcher) and
  `SpacyWorker` (background thread). No Tk code here; keep it that way.
- `test_bolding.py`, `test_scroll_pause.py` — offline tests (see below).

## Threads and data flow

```
transcription thread (CaptionBox.run / on_turn)
    -> ui_q  ("add" text | "live" text | "status")
UI thread: pump() every 50 ms
    -> inserts text, known-term bolding, sentence -> SpacyWorker.submit()
spaCy thread: SpacyWorker._run()
    -> results queue -> pump() -> _apply_spacy_results() adds "bold" tags
```

## Hard rules

1. **Bolding is styling only.** Never delay, reorder or change transcript text for it.
   `on_turn` (transcription thread) must stay cheap: it only enqueues.
2. **Tk is touched only on the UI thread.** Worker threads communicate via queues.
3. **No new network connections.** AssemblyAI is the only one; spaCy loads the
   installed model offline. Tests block sockets to enforce this.
4. **Never print, log or commit the API key.** The app stores it with `keyring` only; it must
   never appear in profile JSON, the log (`%APPDATA%\Lockline Live\lockline.log`) or messages
   (`check_api_key` masks it). It comes from `.env` (git-ignored)
   or the environment. Don't read `.env` contents into output.
5. **`KEY_TERMS`: max 100 terms, each ≤ 50 chars, no duplicates** — `check_key_terms()`
   returns the problems (app shows them under the box); `require_valid_key_terms()` /
   `require_api_key()` exit for terminal use. `live_sdk` must stay importable with no key. `HIGHLIGHT_TERMS` is unlimited and never sent.
6. **Clear must cancel pending bolding** (`_cancel_bolding` bumps `self.gen`).
7. spaCy missing/failing must leave the box fully working (known-term bolding still on).

## Gotchas

- **Text positions:** spaCy results are applied relative to a per-sentence Tk mark
  (left gravity) and re-verified against the stored sentence text before tagging.
  Don't switch to absolute indices — text keeps arriving and old lines get trimmed.
- **Hidden padding:** the text always ends with blank lines tagged `"pad"`; new text
  is inserted at `_ins()` (= start of the pad). `_ensure_pad()` grows the pad on
  resize/zoom so the newest line can be scrolled to line 5 in any box size.
- **Scrolling:** auto-follow keeps `KEEP_FREE_LINES` (2) empty lines under the
  newest text and scrolls `SCROLL_STEP` (1) line at a time. Manual scroll-down
  clamps the newest line at `NEWEST_LINE_ROW` (5). Measure rows by **counting
  display lines on screen** (`newest_line_row`, `_visible_lines`), not with a fixed
  line height — lines containing bold words are taller.
- **Wheel/touchpad:** deltas are accumulated (`_wheel_acc`); touchpads send small deltas.
- **Pause breaks:** inserted in `pump()` before new words after `PAUSE_GAP_SECONDS`
  of silence; grey live words shown before the pause stay above the break.
- **Timers:** exactly one pump timer (`_schedule_pump`); `_destroy()` cancels all
  pending `after` callbacks.
- **Python env:** the project `.venv` (Python 3.13) has everything incl.
  `en_core_web_sm`. Other interpreters on this machine (e.g. Anaconda) lack spaCy;
  `live_box.py` re-launches itself with `.venv` to avoid that.

## Running tests

Always run all four before committing UI, bolding or app changes:

```powershell
.venv\Scripts\python.exe test_bolding.py
.venv\Scripts\python.exe test_bolding.py --no-spacy
.venv\Scripts\python.exe test_scroll_pause.py
.venv\Scripts\python.exe test_app.py
```

Set `PYTHONIOENCODING=utf-8` when piping test output (the tests print emoji).
After changing app code, rebuild (`build\build.ps1`) and check the exe with
`LOCKLINE_SELFTEST` (status "● Live", spaCy "ready").

They create real Tk windows (needs a desktop session), stub out the AssemblyAI
connection (`CaptionBox.start`), and feed words one at a time through `on_turn`.

## Skills

- `.claude/skills/update-interview-terms/SKILL.md` — re-tune `TOPIC_PROMPT`,
  `KEY_TERMS` and `HIGHLIGHT_TERMS` for a new interview / job description.
