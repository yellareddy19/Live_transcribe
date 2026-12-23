"""
Floating live-caption box (Huddlemate-style) for AssemblyAI.

Keep this file in the SAME folder as live_sdk.py and highlighter.py. It uses the
settings in live_sdk.py (TOPIC_PROMPT, KEY_TERMS, SPEECH_MODEL, MODE,
SHOW_LIVE_WORD, AUDIO_SOURCE, HIGHLIGHT_TERMS, BOLD_KNOWN_TERMS, BOLD_SPACY,
BOLD_STYLE, HIGHLIGHT_COLOR, THEME).

API key: put it in the .env file in this folder (ASSEMBLYAI_API_KEY=your_key).

Run (VS Code terminal):
    python live_box.py

Controls:
    drag the top bar to move     drag ANY edge or corner to resize
    mouse wheel scrolls back     End / "⤓ Live" jumps back to live text
    A- / A+   text size          ◐   see-through on/off     🎨  dark / light colours
    ⏸ / ▶    pause / resume      🗑   clear text             ✕  close

Bold words: words from HIGHLIGHT_TERMS are bolded the moment they appear; when a
sentence ends, spaCy (local, offline, background thread) bolds other important
words. Bolding is styling only and never delays the transcript.
"""

import os
import queue
import re
import sys
import threading
import time


def _run_in_project_venv():
    """If this folder has a .venv (with spaCy etc.) but we were started by another
    Python (e.g. Anaconda), restart this script with the .venv Python instead."""
    here = os.path.dirname(os.path.abspath(__file__))
    venv = os.path.join(here, ".venv")
    py = os.path.join(venv, "Scripts", "python.exe") if os.name == "nt" \
        else os.path.join(venv, "bin", "python")
    if os.environ.get("LIVE_BOX_IN_VENV") or not os.path.exists(py):
        return
    if os.path.normcase(os.path.abspath(sys.prefix)) == os.path.normcase(venv):
        return                                       # already running in the .venv
    import subprocess
    print("[live_box] starting with the project's .venv Python (spaCy included)")
    env = dict(os.environ, LIVE_BOX_IN_VENV="1")
    try:
        code = subprocess.call([py, os.path.abspath(__file__), *sys.argv[1:]], env=env)
    except KeyboardInterrupt:
        code = 0
    sys.exit(code)


if __name__ == "__main__":
    _run_in_project_venv()

import tkinter as tk                                 # noqa: E402
import tkinter.font as tkfont                        # noqa: E402

# Make Tk DPI-aware on Windows so text is drawn at full resolution (not blurry).
if sys.platform == "win32":
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # per-monitor aware
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

import live_sdk as cfg
from assemblyai.streaming.v3 import (
    RealTimeEvents,
    RealTimeParameters,
    RealTimeTranscriber,
    RealTimeTranscriberOptions,
)
from highlighter import SpacyWorker, TermMatcher
from reading_tracker import ReadingTracker, norm_word, same_word

# Diagnostics: LOCKLINE_READ_DEBUG=<folder> logs read-along decisions and records the
# read-along mic to that folder (local files only). Off unless set.
READ_DEBUG = os.environ.get("LOCKLINE_READ_DEBUG", "")

# The UI picks up new words this often (ms). 20 ms keeps the wait between a word
# arriving and it appearing at ~10 ms on average; idle ticks cost next to nothing.
PUMP_MS = 20


def _record_debug_audio(gen):
    import wave
    w = wave.open(os.path.join(READ_DEBUG, time.strftime("readalong_mic_%H%M%S.wav")), "wb")
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
    try:
        for chunk in gen:
            w.writeframes(chunk)
            yield chunk
    finally:
        w.close()
        gen.close()

_FINISHING = []     # closed boxes whose session threads were still running (UI thread only)

THEMES = {
    # see = alpha used when see-through is on; start_see = see-through when chosen
    # bold_fg = light-blue colour for bold keywords (background stays the same)
    "dark":  dict(bg="#1E1E1E", bar="#2A2A2A", border="#454545", fg="#FFFFFF",
                  live="#CFCFCF", btn="#E6E6E6", see=0.85, start_see=False,
                  bold_fg="#7CC8FF"),
    "light": dict(bg="#FFFFFF", bar="#F2F2F2", border="#C4C4C4", fg="#000000",
                  live="#555555", btn="#1A1A1A", see=0.88, start_see=True,
                  bold_fg="#1E90FF"),
}
FONT_FAMILY = "Segoe UI Semibold"
BOLD_FAMILIES = ("Segoe UI Black", "Segoe UI")   # first one installed wins
EDGE, CORNER = 6, 12                     # resize handle sizes (px, before DPI scale)
PAD_LINES = 6                            # blank lines kept under the text so it can scroll up
KEEP_FREE_LINES = 2                      # empty lines always kept below the newest text
NEWEST_LINE_ROW = 5                      # scrolled fully down: newest line sits on line 5
WHEEL_LINES_PER_NOTCH = 2                # mouse wheel: lines per notch (touchpads add up)
SCROLL_STEP = 1                          # ...when text reaches them, scroll up this many lines
FOLLOW_RESUME_SECONDS = 20               # after scrolling back, auto-follow resumes after this
SPACING1, SPACING3, PADY = 2, 4, 8
KNOWN_LOOKBACK = 80                      # chars re-checked so multi-word terms can complete
MAX_LINES = 3000                         # oldest lines are dropped after this (long meetings)
READ_BG, READ_FG = "#FFE34D", "#000000"   # read-along: yellow word, black text
WORD_RE = re.compile(r"\S+")
SENTENCE_END = re.compile(r"[.!?]+(?=[\s\"')\]]|$)|\n")


class CaptionBox:
    def __init__(self, settings=None, on_setup=None):
        # settings: object with live_sdk's attribute names (the app's setup screen
        # builds one); None = use live_sdk.py as before. on_setup: if given, a ⚙
        # button closes the box and calls it (back to the setup screen).
        self.cfg = settings if settings is not None else cfg
        self.on_setup = on_setup
        self.ui_q = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.follow = True
        self._last_wheel = 0.0
        self._wheel_acc = 0.0
        self.printed, self.finished, self.shown_end = {}, set(), {}
        # pause break: no words for this long -> next text starts after line breaks
        self.pause_seconds = float(getattr(self.cfg, "PAUSE_GAP_SECONDS", 8))
        self.pause_breaks = int(getattr(self.cfg, "PAUSE_LINE_BREAKS", 2))
        self.last_words_at = None       # time.monotonic() of the last words received

        # --- bolding setup (read settings at start-up) ---
        self.bold_known = bool(getattr(self.cfg, "BOLD_KNOWN_TERMS", True))
        self.matcher = TermMatcher(getattr(self.cfg, "HIGHLIGHT_TERMS", []))
        self.highlight_color = getattr(self.cfg, "HIGHLIGHT_COLOR", None)
        self.bold_style = getattr(self.cfg, "BOLD_STYLE", "blue")
        self.gen = 0                    # bumped by Clear: older spaCy results are ignored
        self.job_id = 0
        self.pending = {}               # job id -> (mark name, sentence text)
        self.nlp_worker = None
        if getattr(self.cfg, "BOLD_SPACY", True):
            self.nlp_worker = SpacyWorker(self.matcher).start()

        # --- read-along: yellow word where the user is reading aloud (2nd session, mic) ---
        self.read_along = bool(getattr(self.cfg, "READ_ALONG", False))
        self.tracker = ReadingTracker() if self.read_along else None
        self.read_q = queue.Queue()     # mic thread -> UI thread
        self.read_words = {}            # mark name -> (length, word text)
        self.live_marks = []            # marks of the grey live words (lv0, lv1, ...)
        self.read_seq = 0
        self.mic_worker = None

        root = self.root = tk.Tk()
        root.title("Live captions")
        root.overrideredirect(True)           # no Windows title bar
        root.attributes("-topmost", True)     # always on top

        s = self.scale = root.winfo_fpixels("1i") / 96.0
        self.min_w, self.min_h = int(320 * s), int(110 * s)
        w, h = int(760 * s), int(270 * s)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{w}x{h}+{(sw - w)//2}+{sh - h - int(90 * s)}")

        inner = self.inner = tk.Frame(root)
        inner.pack(fill="both", expand=True, padx=1, pady=1)

        # --- top bar ---
        bar = self.bar = tk.Frame(inner, height=int(28 * s))
        bar.pack(fill="x", side="top")
        self.status = tk.Label(bar, text="● Connecting…", fg="#E0B000", font=("Segoe UI", 9))
        self.status.pack(side="left", padx=8)
        self.mic_status = tk.Label(bar, text="🎤 …" if self.read_along else "", fg="#9A9A9A",
                                   font=("Segoe UI", 9))
        if self.read_along:
            self.mic_status.pack(side="left")
        self.buttons = []
        for txt, cmd in [("✕", self.close), ("🗑", self.clear), ("🎨", self.cycle_theme),
                         ("◐", self.toggle_alpha),
                         ("A+", lambda: self.zoom(2)), ("A-", lambda: self.zoom(-2))]:
            b = tk.Label(bar, text=txt, font=("Segoe UI", 10), padx=7, cursor="hand2")
            b.pack(side="right")
            b.bind("<Button-1>", lambda e, c=cmd: c())
            self.buttons.append(b)
        if on_setup is not None:
            b = tk.Label(bar, text="⚙", font=("Segoe UI", 10), padx=7, cursor="hand2")
            b.pack(side="right")
            b.bind("<Button-1>", lambda e: self.open_setup())
            self.buttons.append(b)
        self.pause_btn = tk.Label(bar, text="⏸", font=("Segoe UI", 10), padx=7, cursor="hand2")
        self.pause_btn.pack(side="right")
        self.pause_btn.bind("<Button-1>", lambda e: self.toggle_pause())
        self.buttons.append(self.pause_btn)
        self.live_btn = tk.Label(bar, text="⤓ Live", fg="#5DADE2",
                                 font=("Segoe UI", 9), padx=7, cursor="hand2")
        self.live_btn.bind("<Button-1>", lambda e: self.resume_follow())
        for wdg in (bar, self.status):
            wdg.bind("<ButtonPress-1>", self._start_move)
            wdg.bind("<B1-Motion>", self._do_move)

        # --- text area ---
        self.font_obj = tkfont.Font(family=FONT_FAMILY, size=16)
        families = set(tkfont.families(root))
        bold_family = next((f for f in BOLD_FAMILIES if f in families), "TkDefaultFont")
        self.bold_font = tkfont.Font(family=bold_family, size=16, weight="bold")
        self.text = tk.Text(inner, bd=0, highlightthickness=0,
                            wrap="word", padx=14, pady=PADY, cursor="arrow",
                            font=self.font_obj, spacing1=SPACING1, spacing3=SPACING3)
        self.text.pack(fill="both", expand=True)
        self.text.tag_configure("live")
        self.text.tag_configure("bold", font=self.bold_font)   # created after "live" -> wins
        self.text.tag_configure("reading", background=READ_BG, foreground=READ_FG)  # wins over both
        self.text.insert("end", "\n" * PAD_LINES, "pad")
        self.text.mark_set("sent_start", "1.0")
        self.text.mark_gravity("sent_start", "left")
        self.text.configure(state="disabled")
        self.text.bind("<MouseWheel>", self._on_wheel)
        self.text.bind("<Configure>", lambda e: self.root.after_idle(self._on_text_resize))

        # --- resize handles on all 4 edges + 4 corners ---
        self._make_resize_handles()

        theme = getattr(self.cfg, "THEME", "dark")
        self.theme = theme if theme in THEMES else "dark"
        self.apply_theme(self.theme)

        root.bind("<Escape>", lambda e: self.close())
        root.bind("<End>", lambda e: self.resume_follow())
        self._pump_id = None
        self.start()
        self._schedule_pump()

    # ---------- colours ----------
    def apply_theme(self, name):
        th = THEMES[name]
        self.theme = name
        self.root.configure(bg=th["border"])
        self.inner.configure(bg=th["bg"])
        self.bar.configure(bg=th["bar"])
        self.status.configure(bg=th["bar"])
        self.mic_status.configure(bg=th["bar"])
        self.live_btn.configure(bg=th["bar"])
        for b in self.buttons:
            b.configure(bg=th["bar"], fg=th["btn"])
        self.text.configure(bg=th["bg"], fg=th["fg"], insertbackground=th["fg"])
        self.text.tag_configure("live", foreground=th["live"])
        if self.highlight_color:                     # custom colour from live_sdk.py
            color = self.highlight_color
        elif self.bold_style == "blue":              # light-blue bold keywords
            color = th["bold_fg"]
        else:                                        # "plain": just bold, same colour
            color = ""
        self.text.tag_configure("bold", foreground=color)   # background never changes
        for handle, role in self.handles:
            handle.configure(bg=th[role])
        self.see_through = th["start_see"]
        self._set_alpha()

    def cycle_theme(self):
        names = list(THEMES)
        self.apply_theme(names[(names.index(self.theme) + 1) % len(names)])

    def _set_alpha(self):
        self.root.attributes("-alpha", THEMES[self.theme]["see"] if self.see_through else 1.0)

    # ---------- window moving / resizing ----------
    def _make_resize_handles(self):
        e, c = max(4, int(EDGE * self.scale)), max(8, int(CORNER * self.scale))
        specs = {
            "n":  (dict(x=0, y=0, relwidth=1, height=e), "sb_v_double_arrow", "bar"),
            "s":  (dict(x=0, rely=1, anchor="sw", relwidth=1, height=e), "sb_v_double_arrow", "bg"),
            "w":  (dict(x=0, y=0, relheight=1, width=e), "sb_h_double_arrow", "bg"),
            "e":  (dict(relx=1, y=0, anchor="ne", relheight=1, width=e), "sb_h_double_arrow", "bg"),
            "nw": (dict(x=0, y=0, width=c, height=c), "size_nw_se", "bar"),
            "ne": (dict(relx=1, y=0, anchor="ne", width=c, height=c), "size_ne_sw", "bar"),
            "sw": (dict(x=0, rely=1, anchor="sw", width=c, height=c), "size_ne_sw", "bg"),
            "se": (dict(relx=1, rely=1, anchor="se", width=c, height=c), "size_nw_se", "bg"),
        }
        self.handles = []
        for edge, (place, cursor, role) in specs.items():   # corners come last -> on top
            h = tk.Frame(self.root, cursor=cursor, bd=0, highlightthickness=0)
            h.place(**place)
            h.lift()
            h.bind("<ButtonPress-1>", lambda ev, ed=edge: self._start_resize(ev, ed))
            h.bind("<B1-Motion>", lambda ev, ed=edge: self._do_resize(ev, ed))
            self.handles.append((h, role))

    def _start_move(self, e):
        self._mx, self._my = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _do_move(self, e):
        self.root.geometry(f"+{e.x_root - self._mx}+{e.y_root - self._my}")

    def _start_resize(self, e, edge):
        r = self.root
        self._rs = (e.x_root, e.y_root, r.winfo_x(), r.winfo_y(),
                    r.winfo_width(), r.winfo_height())

    def _do_resize(self, e, edge):
        px, py, x0, y0, w0, h0 = self._rs
        dx, dy = e.x_root - px, e.y_root - py
        x, y, w, h = x0, y0, w0, h0
        if "e" in edge:
            w = max(self.min_w, w0 + dx)
        if "w" in edge:
            w = max(self.min_w, w0 - dx)
            x = x0 + (w0 - w)            # keep the right edge still
        if "s" in edge:
            h = max(self.min_h, h0 + dy)
        if "n" in edge:
            h = max(self.min_h, h0 - dy)
            y = y0 + (h0 - h)            # keep the bottom edge still
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    # ---------- scrolling ----------
    def _ins(self):
        """Index where new text goes: just before the blank padding lines."""
        r = self.text.tag_ranges("pad")
        return self.text.index(r[0]) if r else self.text.index("end-1c")

    def _line_h(self):
        return self.font_obj.metrics("linespace") + SPACING1 + SPACING3

    def _autoscroll(self):
        """Keep 2 empty lines below the newest text: when text reaches them, scroll up 1 line."""
        if not self.follow:
            return
        try:
            t = self.text
            t.update_idletasks()
            lh = self._line_h()
            bottom = t.winfo_height() - PADY
            visible = max(1, (bottom - PADY) // lh)
            keep_free = min(KEEP_FREE_LINES, max(0, visible - 1))   # tiny boxes keep fewer
            limit_y = bottom - keep_free * lh + lh // 3            # newest line must end above this
            ins = self._ins()
            if t.dlineinfo(ins) is None:     # far below (burst of text / resize): bring into view
                t.see(ins)
                t.update_idletasks()
            info = t.dlineinfo(ins)
            for _ in range(500):
                if info is None or info[1] + info[3] <= limit_y:
                    break
                t.yview_scroll(SCROLL_STEP, "units")
                t.update_idletasks()
                new = t.dlineinfo(ins)
                if new == info:              # can't scroll any further
                    break
                info = new
        except tk.TclError:
            pass

    def _on_wheel(self, e):
        # Touchpads send many small deltas (e.g. 10-40); add them up so every swipe
        # scrolls. A normal mouse-wheel notch (120) = WHEEL_LINES_PER_NOTCH lines.
        self._wheel_acc += e.delta
        per_line = 120 / WHEEL_LINES_PER_NOTCH
        lines = int(self._wheel_acc / per_line)
        if lines == 0:
            return "break"
        self._wheel_acc -= lines * per_line
        self.text.yview_scroll(-lines, "units")
        self._last_wheel = time.monotonic()
        if lines > 0:                    # scrolled up -> stop following
            self.follow = False
            self.live_btn.pack(side="right")
        else:                            # scrolled down: don't go past the newest text,
            self._clamp_scroll_bottom()  # then resume when the live text is visible
            self.root.after_idle(self._check_follow)
        return "break"

    def _clamp_scroll_bottom(self):
        """Scrolled all the way down: the newest line stops at line 5 of the box
        (earlier lines above it), instead of sliding up into the blank padding."""
        t = self.text
        try:
            t.update_idletasks()
            # line 5; a box too short for line 5 + 2 empty lines keeps the 2 empty lines
            target = max(1, min(NEWEST_LINE_ROW, self._visible_lines() - KEEP_FREE_LINES))
            for _ in range(2000):
                if t.yview()[0] <= 0:
                    break
                row = self.newest_line_row()
                if row is None or row >= target:     # below the view (still reading back),
                    break                            # or already at/under line 5: done
                t.yview_scroll(-1, "units")
                t.update_idletasks()
        except tk.TclError:
            pass

    def _visible_lines(self):
        """Number of display lines that fit COMPLETELY in the box (counted on screen)."""
        t = self.text
        limit = t.winfo_height() - PADY + 1
        idx, n = t.index("@0,0"), 0
        for _ in range(500):
            info = t.dlineinfo(idx)
            if info is None or info[1] + info[3] > limit:
                break
            n += 1
            nxt = t.index(f"{idx} +1 display lines")
            if nxt == idx:
                break
            idx = nxt
        if n == 0:
            return 1
        # lines below the end of the text are not drawn: estimate the rest from line height
        if t.dlineinfo(idx) is None:
            used = t.dlineinfo(t.index("@0,0"))[1]
            n = max(n, (limit - used) // self._line_h())
        return n

    def newest_line_row(self):
        """Display line (1 = top line of the box) holding the newest text; 0 if it is
        above the view, None if it is below the view."""
        t = self.text
        ins, top = self._ins(), t.index("@0,0")
        if t.compare(ins, "<", top):
            return 0
        if t.dlineinfo(ins) is None:
            return None
        n = t.count(top, ins, "displaylines")
        return (n[0] if n else 0) + 1

    def _check_follow(self):
        if not self.follow and self.text.dlineinfo(self._ins()) is not None:
            self.resume_follow()

    def resume_follow(self):
        self.follow = True
        self.live_btn.pack_forget()
        self.text.see(self._ins())
        self._clamp_scroll_bottom()
        self._autoscroll()

    # ---------- bolding (UI thread only) ----------
    def _bold_known(self, start):
        """Bold highlight-list terms in the text added since `start` (plus a little before)."""
        if not self.bold_known or self.matcher.size == 0:
            return
        t = self.text
        s = t.index(f"{start} - {KNOWN_LOOKBACK}c")
        chunk = t.get(s, self._ins())
        skip = 0
        if t.compare(s, ">", "1.0"):     # don't start matching in the middle of a word
            m = re.search(r"\s", chunk)
            skip = m.end() if m else len(chunk)
        for a, b in self.matcher.find(chunk[skip:]):
            t.tag_add("bold", f"{s} + {skip + a}c", f"{s} + {skip + b}c")

    def _spacy_on(self):
        w = self.nlp_worker
        return w is not None and w.state != "failed"

    def _note_sentences(self, idx, added):
        """Called after `added` was inserted at `idx`: queue each finished sentence for spaCy."""
        if not self._spacy_on():
            return
        t = self.text
        for m in SENTENCE_END.finditer(added):
            if m.group(0) == "\n":
                end, nxt = m.start(), m.end()
            else:
                end = nxt = m.end()
            self._submit_sentence(t.index("sent_start"), t.index(f"{idx} + {end}c"))
            t.mark_set("sent_start", f"{idx} + {nxt}c")

    def _submit_sentence(self, a, b):
        t = self.text
        sentence = t.get(a, b)
        if not sentence.strip():
            return
        self.job_id += 1
        mark = f"sj{self.job_id}"
        t.mark_set(mark, a)
        t.mark_gravity(mark, "left")
        if self.nlp_worker.submit(self.gen, self.job_id, sentence):
            self.pending[self.job_id] = (mark, sentence)
        else:
            t.mark_unset(mark)

    def _apply_spacy_results(self):
        w = self.nlp_worker
        if w is None:
            return
        t = self.text
        for _ in range(100):             # bounded per tick so the UI never stalls
            try:
                gen, job, spans = w.results.get_nowait()
            except queue.Empty:
                break
            entry = self.pending.pop(job, None)
            if entry is None:            # cancelled by Clear (or already handled)
                continue
            mark, sentence = entry
            try:
                if gen == self.gen and spans and \
                        t.get(mark, f"{mark} + {len(sentence)}c") == sentence:
                    for a, b in spans:
                        t.tag_add("bold", f"{mark} + {a}c", f"{mark} + {b}c")
            finally:
                t.mark_unset(mark)

    def _cancel_bolding(self):
        self.gen += 1
        for mark, _ in self.pending.values():
            try:
                self.text.mark_unset(mark)
            except tk.TclError:
                pass
        self.pending.clear()

    def _trim(self):
        """Drop the oldest lines in very long meetings so the box stays fast."""
        t = self.text
        last = int(t.index(self._ins()).split(".")[0])      # last text line (pad excluded)
        if last > MAX_LINES + 200:
            t.configure(state="normal")
            t.delete("1.0", f"{last - MAX_LINES}.0")
            t.configure(state="disabled")

    def _ensure_pad(self):
        """Keep enough hidden blank lines under the text so the newest line can be
        scrolled up to line 5 however tall the box is (grows on resize / A-)."""
        t = self.text
        try:
            lh = self._line_h()
            visible = max(1, (t.winfo_height() - 2 * PADY) // lh)
            need = max(PAD_LINES, visible + 2)
            r = t.tag_ranges("pad")
            have = len(t.get(r[0], r[-1])) if r else 0
            if need > have:
                t.configure(state="normal")
                t.insert("end", "\n" * (need - have), "pad")
                t.configure(state="disabled")
        except tk.TclError:
            pass

    def _on_text_resize(self, _event=None):
        self._ensure_pad()
        self._autoscroll()

    # ---------- buttons ----------
    def zoom(self, d):
        size = max(9, min(40, self.font_obj.cget("size") + d))
        self.font_obj.configure(size=size)
        self.bold_font.configure(size=size)
        self.root.after_idle(self._on_text_resize)

    def toggle_alpha(self):
        self.see_through = not self.see_through
        self._set_alpha()

    def clear(self):
        self._cancel_bolding()
        self._reset_reading()
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", "\n" * PAD_LINES, "pad")
        self.text.mark_set("sent_start", "1.0")
        self.text.configure(state="disabled")
        self._ensure_pad()
        self.text.yview_moveto(0)
        self.resume_follow()

    def toggle_pause(self):
        if self.worker and self.worker.is_alive():
            self.stop_event.set()
            self.pause_btn.configure(text="▶")
            self.set_status("⏸ Paused", "#9A9A9A")
        else:
            self.pause_btn.configure(text="⏸")
            self.start()

    def open_setup(self):
        """⚙: close this box, then go back to the setup screen."""
        self._go_setup = True
        self.close()

    def close(self):
        self.stop_event.set()
        if self.nlp_worker:
            self.nlp_worker.stop()
        self.root.after(300, self._destroy)

    def _destroy(self):
        self._pump_id = None
        try:                                 # cancel every pending timer / idle callback
            for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(job)
        except tk.TclError:
            pass
        self.root.destroy()
        self._wait_for_sessions()
        # A session still finishing keeps a reference to this box. Keep the box referenced
        # from the UI thread too, so its Tk objects are never freed by that worker
        # thread (Tcl aborts the app then). Boxes whose sessions ended are dropped here.
        _FINISHING[:] = [b for b in _FINISHING + [self] if b._sessions_alive()]
        if getattr(self, "_go_setup", False) and self.on_setup:
            self.on_setup()

    def _sessions_alive(self):
        return any(isinstance(t, threading.Thread) and t.is_alive()
                   for t in (getattr(self, "worker", None), getattr(self, "mic_worker", None)))

    def _wait_for_sessions(self, timeout=3.0):
        """After the window is gone, give the AssemblyAI sessions up to `timeout` s to
        end properly. Otherwise a quick restart can hit "Too many concurrent sessions"
        because the old sessions are still open on the server."""
        deadline = time.monotonic() + timeout
        for t in (getattr(self, "worker", None), getattr(self, "mic_worker", None)):
            if isinstance(t, threading.Thread) and t.is_alive() \
                    and t is not threading.current_thread():
                t.join(max(0.0, deadline - time.monotonic()))

    def set_status(self, txt, color):
        self.status.configure(text=txt, fg=color)

    # ---------- transcription thread ----------
    def start(self):
        self.stop_event = threading.Event()
        self.printed, self.finished, self.shown_end = {}, set(), {}
        self.worker = threading.Thread(target=self.run, daemon=True)
        self.worker.start()
        if self.read_along:
            self.mic_worker = threading.Thread(target=self.run_mic, args=(self.stop_event,),
                                               daemon=True)
            self.mic_worker.start()

    def audio_chunks(self, stop, gen=None):
        if gen is None:
            gen = self.cfg.computer_audio_stream() if self.cfg.AUDIO_SOURCE == "computer" \
                else self.cfg.microphone_stream(getattr(self.cfg, "MIC_DEVICE", "") or None)
        try:
            for chunk in gen:
                if stop.is_set():
                    break
                yield chunk
        finally:
            gen.close()

    # AssemblyAI refuses a session when an account opens too many at once / too quickly
    # (e.g. several quick restarts), and Windows now and then refuses to start a sound
    # device for a while. Those errors are retried after these waits (s).
    BUSY_RETRY_WAITS = (2, 4, 8, 15, 15, 15)

    @staticmethod
    def _retry_reason(text):
        """'AssemblyAI busy' / 'Audio device busy' for errors worth retrying, else None."""
        t = str(text).lower()
        if "too many" in t or "concurrent" in t or "rate limit" in t or "1008" in t:
            return "AssemblyAI busy"
        if "unanticipated host error" in t or "-9999" in t:
            return "Audio device busy"
        return None

    def _session(self, stop, kind, live_text, prefix, on_turn, make_audio):
        """One AssemblyAI session. `kind` is the ui_q message type ("status" or "mic").
        A "busy" refusal (AssemblyAI or sound device) is retried (status shows ⏳);
        other errors are shown and end it."""
        q = self.ui_q
        waits = list(self.BUSY_RETRY_WAITS)
        while not stop.is_set():
            errors = []

            def on_error(c, e):
                errors.append(str(e))
                if not (self._retry_reason(e) and waits):
                    q.put((kind, f"{prefix}⚠ {e}", "#FF6B6B"))
            client = RealTimeTranscriber(RealTimeTranscriberOptions(
                api_key=self.cfg.API_KEY, api_host="streaming.assemblyai.com"))
            client.on(RealTimeEvents.Begin, lambda c, e: q.put((kind, live_text, "#3CCB5A")))
            client.on(RealTimeEvents.Turn, lambda c, e: on_turn(e))
            client.on(RealTimeEvents.Error, on_error)
            audio = self.audio_chunks(stop, make_audio())
            try:
                client.connect(RealTimeParameters(
                    sample_rate=self.cfg.SAMPLE_RATE, speech_model=self.cfg.SPEECH_MODEL,
                    mode=self.cfg.MODE, prompt=self.cfg.TOPIC_PROMPT,
                    keyterms_prompt=self.cfg.KEY_TERMS))
                client.stream(audio)
            except Exception as ex:  # show problems in the box instead of crashing
                errors.append(str(ex))
                if not (self._retry_reason(ex) and waits):
                    q.put((kind, f"{prefix}⚠ {ex}", "#FF6B6B"))
            finally:
                # Release the sound device now (stream() can return mid-way when the
                # server refuses), so a retry or restart can open it again.
                try:
                    audio.close()
                except Exception:
                    pass
                try:
                    client.disconnect(terminate=True)
                except Exception:
                    pass
            reason = self._retry_reason(errors[-1]) if errors else None
            if stop.is_set() or not reason or not waits:
                return
            wait = waits.pop(0)
            q.put((kind, f"{prefix}⏳ {reason} – retrying in {wait}s", "#E0B341"))
            stop.wait(wait)

    def run(self):
        stop = self.stop_event
        self._session(stop, "status", "● Live", "", self.on_turn, lambda: None)

    def run_mic(self, stop):
        """Read-along: a second AssemblyAI session on the microphone. Its words are
        never shown; they only move the yellow highlight (see reading_tracker.py).
        Mic problems never stop the main captions."""
        def make_audio():
            gen = self.cfg.microphone_stream(getattr(self.cfg, "MIC_DEVICE", "") or None)
            return _record_debug_audio(gen) if READ_DEBUG else gen
        self._session(stop, "mic", "🎤 Read-along", "🎤 ", self.on_read_turn, make_audio)

    def on_read_turn(self, event):
        """Mic thread: only enqueue (cheap)."""
        words = [self.cfg._get(w, "text", "") for w in (self.cfg._get(event, "words") or [])]
        self.read_q.put((self.cfg._get(event, "turn_order", 0), words,
                         bool(self.cfg._get(event, "end_of_turn"))))

    # ---------- read-along (UI thread) ----------
    def _note_words(self, idx, added):
        """Called after `added` was inserted at `idx`: remember each word's place."""
        if self.tracker is None:
            return
        t = self.text
        now = time.monotonic()
        for m in WORD_RE.finditer(added):
            raw = m.group(0)
            core = raw.strip(".,!?;:\"'()[]{}<>`“”‘’…")
            if not any(ch.isalnum() for ch in core):
                continue
            self.read_seq += 1
            mark = f"rw{self.read_seq}"
            t.mark_set(mark, f"{idx} + {m.start() + raw.find(core)}c")
            t.mark_gravity(mark, "left")
            self.read_words[mark] = (len(core), core)
            for old in self.tracker.add_word(mark, core, now):
                self.read_words.pop(old, None)
                try:
                    t.mark_unset(old)
                except tk.TclError:
                    pass

    def _note_live(self, idx, text):
        """The grey live words were redrawn as `text` at `idx`: read-along follows them
        too (with this model, words stay grey until the speaker pauses)."""
        if self.tracker is None:
            return
        t = self.text
        for mark in self.live_marks:
            self.read_words.pop(mark, None)
            try:
                t.mark_unset(mark)
            except tk.TclError:
                pass
        self.live_marks = []
        items = []
        for m in WORD_RE.finditer(text):
            raw = m.group(0)
            core = raw.strip(".,!?;:\"'()[]{}<>`“”‘’…")
            if not any(ch.isalnum() for ch in core):
                continue
            mark = f"lv{len(self.live_marks)}"
            t.mark_set(mark, f"{idx} + {m.start() + raw.find(core)}c")
            t.mark_gravity(mark, "left")
            self.read_words[mark] = (len(core), core)
            self.live_marks.append(mark)
            items.append((mark, core))
        self.tracker.set_live(items)

    def _apply_reading(self):
        """Feed what the user said to the tracker; move the yellow word if needed."""
        if self.tracker is None:
            return
        moved = None
        for _ in range(200):
            try:
                turn, words, end = self.read_q.get_nowait()
            except queue.Empty:
                break
            key = self.tracker.hear(turn, words, end)
            if key is not None:
                moved = key
            if READ_DEBUG:
                self._debug_reading(turn, words, end, key)
        if moved is not None:
            self._show_reading(moved)

    def _debug_reading(self, turn, words, end, key):
        """LOCKLINE_READ_DEBUG only: log what the mic heard and what the highlight did."""
        tr = self.tracker
        now = tr.clock()
        heard = [norm_word(w) for w in words][-6:]
        last = heard[-1] if heard else ""
        allw = tr.all_words()
        too_new = [w.norm for w in allw if now - w.t < tr.echo_seconds and last
                   and same_word(last, w.norm)]
        newest = " ".join(f"{w.norm}({now - w.t:.1f}s)" for w in allw[-6:]) + f" [{len(tr.live)} live]"
        cur = self.read_words.get(tr.current_key(), (0, "-"))[1] if tr.pos is not None else "-"
        line = (f"{time.strftime('%H:%M:%S')} turn={turn} end={int(end)} heard=[{' '.join(heard)}]"
                f" -> {'MOVED to ' + self.read_words.get(key, (0, '?'))[1] if key else 'no move'}"
                f" | yellow={cur} | newest: {newest}"
                + (f" | last word only in too-new text: {too_new}" if too_new and not key else ""))
        try:
            with open(os.path.join(READ_DEBUG, "readalong_debug.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def _show_reading(self, mark):
        t = self.text
        t.tag_remove("reading", "1.0", "end")
        entry = self.read_words.get(mark)
        if not entry:
            return
        n, word = entry
        try:
            if t.get(mark, f"{mark} + {n}c") == word:   # text still there (not trimmed/cleared)
                t.tag_add("reading", mark, f"{mark} + {n}c")
        except tk.TclError:
            pass

    def _reset_reading(self):
        if self.tracker is None:
            return
        self.tracker.reset()
        for mark in self.read_words:
            try:
                self.text.mark_unset(mark)
            except tk.TclError:
                pass
        self.read_words.clear()
        self.live_marks = []
        while not self.read_q.empty():
            try:
                self.read_q.get_nowait()
            except queue.Empty:
                break

    def on_turn(self, event):
        turn = self.cfg._get(event, "turn_order", 0)
        if turn in self.finished:
            return
        end = bool(self.cfg._get(event, "end_of_turn"))
        locked, live = self.cfg.split_words(event)
        if end:
            locked, live = locked + live, []
        done = self.printed.get(turn, 0)
        new, self.printed[turn], self.shown_end[turn] = self.cfg.new_locked_words(
            event, locked, done, self.shown_end.get(turn))
        if new:
            self.ui_q.put(("add", ("" if done == 0 else " ") + " ".join(new)))
        if end:
            self.finished.add(turn)
            self.ui_q.put(("live", ""))
            self.ui_q.put(("add", "\n"))
        elif self.cfg.SHOW_LIVE_WORD:
            space = " " if self.printed.get(turn, 0) else ""
            self.ui_q.put(("live", (space + " ".join(live)) if live else ""))

    # ---------- UI updates (main thread) ----------
    def pump(self):
        changed = False
        batch_start = None
        try:
            while True:
                msg = self.ui_q.get_nowait()
                if msg[0] == "status":
                    self.set_status(msg[1][:90], msg[2])
                    continue
                if msg[0] == "mic":
                    self.mic_status.configure(text=msg[1][:60], fg=msg[2])
                    continue
                t = self.text
                t.configure(state="normal")
                ranges = t.tag_ranges("live")
                prev_live = ""
                if ranges:
                    prev_live = t.get(ranges[0], ranges[-1])
                    t.delete(ranges[0], ranges[-1])
                idx = self._ins()
                if batch_start is None:
                    batch_start = idx
                text = msg[1]
                if text.strip():                     # real words (not just a line break)
                    now = time.monotonic()
                    if self.last_words_at is not None and \
                            now - self.last_words_at > self.pause_seconds:
                        if msg[0] == "add":          # words already shown before the pause
                            head, text = self._split_spoken_before(text, prev_live)
                            if head:
                                t.insert(idx, head, ())
                                self._note_sentences(idx, head)
                                self._note_words(idx, head)
                                idx = self._ins()
                        idx = self._insert_pause_break(idx)
                    self.last_words_at = now
                    if idx.endswith(".0"):           # start of a line: no leading space
                        text = text.lstrip(" ")
                elif text == "\n" and self._ends_with_break(idx):
                    text = ""                        # turn ended right after a pause break
                if msg[0] == "add":
                    t.insert(idx, text, ())
                elif msg[0] == "live" and text:
                    t.insert(idx, text, "live")
                if msg[0] == "live":
                    try:
                        self._note_live(idx, text)
                    except tk.TclError:
                        pass
                t.configure(state="disabled")
                changed = True
                if msg[0] == "add":
                    try:
                        self._note_sentences(idx, text)
                        self._note_words(idx, text)
                    except tk.TclError:
                        pass
        except queue.Empty:
            pass
        except tk.TclError:
            return  # window was closed
        try:
            if changed:
                # Words are already in the widget; this only adds a tag (microseconds)
                # before the same screen redraw, so the words are never delayed.
                try:
                    self._bold_known(batch_start)
                except tk.TclError:
                    pass
                self._autoscroll()
                self._trim()
            if not self.follow and time.monotonic() - self._last_wheel > FOLLOW_RESUME_SECONDS:
                self.resume_follow()             # scrolled back a while ago: go live again
            self._apply_spacy_results()
            if changed and self.tracker is not None and self.tracker.pos is not None:
                self._show_reading(self.tracker.current_key())   # text was redrawn
            self._apply_reading()
            self._schedule_pump()
        except tk.TclError:
            pass  # window was closed

    @staticmethod
    def _split_spoken_before(text, prev_live):
        """If `text` starts with the grey live words that were on screen before the
        pause (now confirmed), return (those words, the rest); else ("", text)."""
        n = len(prev_live.split())
        if not n:
            return "", text
        norm = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())
        words = list(re.finditer(r"\S+", text))
        if len(words) < n or [norm(m.group(0)) for m in words[:n]] != \
                [norm(w) for w in prev_live.split()]:
            return "", text
        cut = words[n - 1].end()
        return text[:cut], text[cut:]

    def _ends_with_break(self, idx):
        k = max(1, self.pause_breaks)
        return self.pause_breaks > 0 and self.text.get(f"{idx} - {k}c", idx) == "\n" * k

    def _insert_pause_break(self, idx):
        """After a silence, make the next text start `pause_breaks` line breaks below
        the last text (counting any line break already there). Returns the new index."""
        t = self.text
        if self.pause_breaks <= 0 or not t.get(f"{idx} - 200c", idx).strip():
            return idx                               # nothing above to separate from
        before = t.get(f"{idx} - {self.pause_breaks}c", idx)
        need = self.pause_breaks - (len(before) - len(before.rstrip("\n")))
        if need > 0:
            t.insert(idx, "\n" * need, ())
            try:
                self._note_sentences(idx, "\n" * need)   # sentence before the pause is done
            except tk.TclError:
                pass
        return self._ins()

    def _schedule_pump(self):
        """Exactly one pending pump timer at any time."""
        if self._pump_id is not None:
            try:
                self.root.after_cancel(self._pump_id)
            except tk.TclError:
                pass
        self._pump_id = self.root.after(PUMP_MS, self.pump)


if __name__ == "__main__":
    cfg.require_valid_key_terms()
    cfg.require_api_key()
    CaptionBox().root.mainloop()
