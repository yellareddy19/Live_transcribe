"""
Lockline Live setup screen: API key, profile, model / mode / audio / theme and the
4 paste boxes. Start validates everything and returns the settings for CaptionBox.

Tk is used only on this (the UI) thread; the key test runs in a worker thread and
reports back through a queue.
"""

import os
import queue
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox, simpledialog

import profiles as pf

C = dict(bg="#1E1E1E", panel="#252526", field="#2D2D30", border="#3C3C3C", fg="#F2F2F2",
         dim="#A8A8A8", accent="#3A8DDE", accent_fg="#FFFFFF", ok="#3CCB5A",
         warn="#E0B000", err="#FF6B6B", btn="#3A3A3D")
DEFAULT_NAME = "Default"


resource_path = pf.resource_path


def read_chatgpt_prompt():
    try:
        with open(resource_path("chatgpt_prompt.md"), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


class SetupWindow:
    def __init__(self):
        self.result = None                    # settings object when Start succeeds
        self._test_q = queue.Queue()
        self._testing = False
        root = self.root = tk.Tk()
        root.title("Lockline Live - Setup")
        root.configure(bg=C["bg"])
        try:
            root.iconbitmap(default=resource_path(os.path.join("assets", "lockline.ico")))
        except tk.TclError:
            pass
        s = self.scale = root.winfo_fpixels("1i") / 96.0
        self.font = tkfont.Font(family="Segoe UI", size=10)
        self.font_b = tkfont.Font(family="Segoe UI Semibold", size=10)
        self.font_h = tkfont.Font(family="Segoe UI Semibold", size=16)
        self.font_mono = tkfont.Font(family="Consolas", size=10)
        w, h = int(900 * s), int(860 * s)
        sh = root.winfo_screenheight()
        h = min(h, sh - int(80 * s))
        root.geometry(f"{w}x{h}+{max(0, (root.winfo_screenwidth() - w) // 2)}+{max(0, (sh - h) // 2 - int(20 * s))}")
        root.minsize(int(640 * s), int(420 * s))

        self._build_scroll_area()
        self._build_form()
        self._load_initial()
        root.bind_all("<MouseWheel>", self._on_wheel, add="+")
        root.protocol("WM_DELETE_WINDOW", self.cancel)
        root.after(100, self._poll_test)

    # ---------------------------------------------------------------- layout
    def _build_scroll_area(self):
        outer = tk.Frame(self.root, bg=C["bg"])
        outer.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(outer, bg=C["bg"], highlightthickness=0, bd=0)
        sb = tk.Scrollbar(outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.form = tk.Frame(self.canvas, bg=C["bg"])
        self._win = self.canvas.create_window(0, 0, window=self.form, anchor="nw")
        self.form.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))

        bottom = tk.Frame(self.root, bg=C["panel"])
        bottom.pack(fill="x", side="bottom", before=outer)
        self.msg = tk.Label(bottom, text="", bg=C["panel"], fg=C["dim"], font=self.font,
                            anchor="w", justify="left")
        self.msg.pack(side="left", fill="x", expand=True, padx=14, pady=10)
        self.start_btn = self._button(bottom, "Start  ▶", self.start, primary=True)
        self.start_btn.pack(side="right", padx=(6, 14), pady=10)
        self._button(bottom, "Copy ChatGPT prompt", self.copy_prompt).pack(side="right", pady=10)

    def _on_wheel(self, e):
        w = e.widget
        if isinstance(w, (str, tk.Text)):
            return                            # text boxes scroll themselves; menus are strings
        try:
            if w.winfo_toplevel() is not self.root:
                return
        except (tk.TclError, AttributeError):
            return
        self.canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")

    def _button(self, parent, text, cmd, primary=False):
        b = tk.Button(parent, text=text, command=cmd, font=self.font_b, relief="flat",
                      bd=0, padx=14, pady=5, cursor="hand2",
                      bg=C["accent"] if primary else C["btn"], fg=C["accent_fg"] if primary else C["fg"],
                      activebackground=C["accent"] if primary else C["border"],
                      activeforeground=C["fg"])
        return b

    def _label(self, parent, text, bold=False, fg=None, **kw):
        return tk.Label(parent, text=text, bg=kw.pop("bg", C["bg"]), fg=fg or C["fg"],
                        font=self.font_b if bold else self.font, anchor="w", justify="left", **kw)

    def _option(self, parent, choices, var_label):
        """Dropdown of (value, label) choices; var_label holds the shown label."""
        om = tk.OptionMenu(parent, var_label, *[lbl for _, lbl in choices])
        om.configure(bg=C["field"], fg=C["fg"], activebackground=C["border"], activeforeground=C["fg"],
                     highlightthickness=1, highlightbackground=C["border"], relief="flat",
                     font=self.font, anchor="w", bd=0, indicatoron=True)
        om["menu"].configure(bg=C["field"], fg=C["fg"], activebackground=C["accent"],
                             activeforeground=C["accent_fg"], font=self.font)
        return om

    def _textbox(self, parent, height, mono=True):
        frame = tk.Frame(parent, bg=C["border"])
        t = tk.Text(frame, height=height, wrap="word" if not mono else "none", undo=True,
                    bg=C["field"], fg=C["fg"], insertbackground=C["fg"], relief="flat", bd=0,
                    padx=8, pady=6, font=self.font_mono if mono else self.font,
                    selectbackground=C["accent"])
        ys = tk.Scrollbar(frame, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True, padx=1, pady=1)
        t.bind("<<Modified>>", lambda e, tb=t: self._on_modified(tb))
        return frame, t

    def _build_form(self):
        f = self.form
        px = 18
        tk.Label(f, text="Lockline Live", bg=C["bg"], fg=C["fg"], font=self.font_h, anchor="w"
                 ).pack(fill="x", padx=px, pady=(16, 0))
        self._label(f, "Paste the 4 blocks from the ChatGPT prompt, pick your options and press Start.",
                    fg=C["dim"]).pack(fill="x", padx=px, pady=(0, 10))

        # --- profile ---
        row = tk.Frame(f, bg=C["bg"])
        row.pack(fill="x", padx=px, pady=4)
        self._label(row, "Profile", bold=True, width=18).pack(side="left")
        self.profile_var = tk.StringVar()
        self.profile_menu = tk.OptionMenu(row, self.profile_var, "")
        self._style_menu(self.profile_menu)
        self.profile_menu.pack(side="left", fill="x", expand=True)
        self._button(row, "Save as…", self.save_as).pack(side="left", padx=(8, 0))
        self._button(row, "Delete", self.delete_profile).pack(side="left", padx=(6, 0))

        # --- API key ---
        row = tk.Frame(f, bg=C["bg"])
        row.pack(fill="x", padx=px, pady=(10, 0))
        self._label(row, "AssemblyAI API key", bold=True, width=18).pack(side="left")
        self.key_var = tk.StringVar()
        self.key_entry = tk.Entry(row, textvariable=self.key_var, show="•", bg=C["field"], fg=C["fg"],
                                  insertbackground=C["fg"], relief="flat", font=self.font_mono,
                                  highlightthickness=1, highlightbackground=C["border"],
                                  highlightcolor=C["accent"])
        self.key_entry.pack(side="left", fill="x", expand=True, ipady=4)
        self.show_var = tk.BooleanVar(value=False)
        tk.Checkbutton(row, text="Show", variable=self.show_var, command=self._toggle_show,
                       bg=C["bg"], fg=C["fg"], selectcolor=C["field"], activebackground=C["bg"],
                       activeforeground=C["fg"], font=self.font).pack(side="left", padx=(8, 0))
        self.test_btn = self._button(row, "Test", self.test_key)
        self.test_btn.pack(side="left", padx=(6, 0))
        self.key_msg = self._label(f, "Stored in Windows Credential Manager - never in a file.",
                                   fg=C["dim"])
        self.key_msg.pack(fill="x", padx=px + int(150 * self.scale), pady=(2, 6))

        # --- options grid ---
        grid = tk.Frame(f, bg=C["bg"])
        grid.pack(fill="x", padx=px, pady=4)
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)
        self.model_var, self.mode_var = tk.StringVar(), tk.StringVar()
        self.audio_var, self.theme_var = tk.StringVar(), tk.StringVar()
        for r, c, title, choices, var in [
                (0, 0, "Speech model", pf.MODELS, self.model_var),
                (0, 2, "Mode", pf.MODES, self.mode_var),
                (1, 0, "Audio source", pf.AUDIO_SOURCES, self.audio_var),
                (1, 2, "Theme", pf.THEMES, self.theme_var)]:
            self._label(grid, title, bold=True, width=18 if c == 0 else 8).grid(
                row=r, column=c, sticky="w", pady=3, padx=(0 if c == 0 else 14, 0))
            self._option(grid, choices, var).grid(row=r, column=c + 1, sticky="ew", pady=3)
        self.read_var = tk.BooleanVar(value=False)
        self._label(grid, "Read-along", bold=True, width=18).grid(row=2, column=0, sticky="w", pady=3)
        tk.Checkbutton(grid, variable=self.read_var, bg=C["bg"], fg=C["fg"], selectcolor=C["field"],
                       activebackground=C["bg"], activeforeground=C["fg"], font=self.font, anchor="w",
                       text="Yellow highlight follows the word I read aloud (uses my microphone, "
                            "a 2nd AssemblyAI session; OK if muted in Zoom)"
                       ).grid(row=2, column=1, columnspan=3, sticky="w", pady=3)
        self.mic_var = tk.StringVar()
        self.mic_choices = pf.microphone_choices()
        self._label(grid, "Microphone", bold=True, width=18).grid(row=3, column=0, sticky="w", pady=3)
        self.mic_menu = self._option(grid, self.mic_choices, self.mic_var)
        self.mic_menu.grid(row=3, column=1, columnspan=3, sticky="ew", pady=3)

        # --- paste boxes ---
        self.boxes, self.counters, self.notes = {}, {}, {}
        specs = [
            ("topic_prompt", "TOPIC_PROMPT", "One paragraph - sent to AssemblyAI as context.", 5, False),
            ("key_terms", "KEY_TERMS", "One term per line - sent to AssemblyAI (max 100, each ≤ 50 chars).", 10, True),
            ("master_terms", "MASTER_TERMS", "One term per line - bolded on screen, never sent.", 9, True),
            ("extra_terms", "EXTRA_HIGHLIGHT_TERMS", "One term per line - bolded on screen, never sent.", 9, True),
        ]
        for name, title, hint, height, mono in specs:
            head = tk.Frame(f, bg=C["bg"])
            head.pack(fill="x", padx=px, pady=(14, 2))
            self._label(head, title, bold=True).pack(side="left")
            self._label(head, "   " + hint, fg=C["dim"]).pack(side="left")
            cnt = self._label(head, "", fg=C["dim"])
            cnt.pack(side="right")
            frame, t = self._textbox(f, height, mono)
            frame.pack(fill="x", padx=px)
            note = self._label(f, "", fg=C["err"], wraplength=int(820 * self.scale))
            note.pack(fill="x", padx=px, pady=(2, 0))
            self.boxes[name], self.counters[name], self.notes[name] = t, cnt, note
        self.total_lbl = self._label(f, "", fg=C["dim"])
        self.total_lbl.pack(fill="x", padx=px, pady=(10, 18))

    def _style_menu(self, om):
        om.configure(bg=C["field"], fg=C["fg"], activebackground=C["border"], activeforeground=C["fg"],
                     highlightthickness=1, highlightbackground=C["border"], relief="flat",
                     font=self.font, anchor="w", bd=0)
        om["menu"].configure(bg=C["field"], fg=C["fg"], activebackground=C["accent"],
                             activeforeground=C["accent_fg"], font=self.font)

    # ---------------------------------------------------------------- data in/out
    def _load_initial(self):
        names = pf.list_profiles()
        if not names:
            pf.save_profile(DEFAULT_NAME, pf.default_profile())
            names = pf.list_profiles()
        last = pf.get_last_profile()
        self.current = last if last in names else names[0]
        self._refresh_profiles()
        self.fill(pf.load_profile(self.current) or pf.default_profile())
        self.key_var.set(pf.get_api_key())

    def _refresh_profiles(self):
        menu = self.profile_menu["menu"]
        menu.delete(0, "end")
        for n in pf.list_profiles():
            menu.add_command(label=n, command=lambda v=n: self.switch_profile(v))
        self.profile_var.set(self.current)

    @staticmethod
    def _label_for(choices, value):
        d = dict(choices)
        return d.get(value, choices[0][1])

    @staticmethod
    def _value_for(choices, label):
        for v, l in choices:
            if l == label:
                return v
        return choices[0][0]

    def fill(self, data):
        for name, t in self.boxes.items():
            t.delete("1.0", "end")
            t.insert("1.0", data.get(name, ""))
            t.edit_reset()
            t.edit_modified(False)
        self.model_var.set(self._label_for(pf.MODELS, data.get("model")))
        self.mode_var.set(self._label_for(pf.MODES, data.get("mode")))
        self.audio_var.set(self._label_for(pf.AUDIO_SOURCES, data.get("audio")))
        self.theme_var.set(self._label_for(pf.THEMES, data.get("theme")))
        self.read_var.set(str(data.get("read_along", "0")) == "1")
        self._set_mic_choices(data.get("mic", ""))
        for n in self.notes.values():
            n.configure(text="")
        self.update_counters()

    def _set_mic_choices(self, saved):
        self.mic_choices = pf.microphone_choices(saved)
        menu = self.mic_menu["menu"]
        menu.delete(0, "end")
        for _, label in self.mic_choices:
            menu.add_command(label=label, command=tk._setit(self.mic_var, label))
        self.mic_var.set(self._label_for(self.mic_choices, saved))

    def fields(self):
        d = {name: t.get("1.0", "end-1c") for name, t in self.boxes.items()}
        d["model"] = self._value_for(pf.MODELS, self.model_var.get())
        d["mode"] = self._value_for(pf.MODES, self.mode_var.get())
        d["audio"] = self._value_for(pf.AUDIO_SOURCES, self.audio_var.get())
        d["theme"] = self._value_for(pf.THEMES, self.theme_var.get())
        d["read_along"] = "1" if self.read_var.get() else "0"
        d["mic"] = self._value_for(self.mic_choices, self.mic_var.get())
        return d

    # ---------------------------------------------------------------- counters
    def _on_modified(self, t):
        if t.edit_modified():
            t.edit_modified(False)
            if getattr(self, "_count_job", None):
                self.root.after_cancel(self._count_job)
            self._count_job = self.root.after(250, self.update_counters)

    def update_counters(self):
        self._count_job = None
        f = self.fields()
        prompt = pf.parse_prompt(f["topic_prompt"])
        self.counters["topic_prompt"].configure(text=f"{len(prompt.split())} words", fg=C["dim"])
        kt = pf.parse_terms(f["key_terms"])
        n = len(kt)
        color = C["err"] if n > pf.MAX_KEY_TERMS or n == 0 else (
            C["warn"] if n < pf.RECOMMENDED_MIN_KEY_TERMS else C["ok"])
        self.counters["key_terms"].configure(text=f"{n}/{pf.MAX_KEY_TERMS}", fg=color)
        allb = list(kt)
        for box in ("master_terms", "extra_terms"):
            terms = pf.parse_terms(f[box])
            allb += terms
            self.counters[box].configure(text=f"{len(pf.unique(terms))} terms", fg=C["dim"])
        self.total_lbl.configure(text=f"Bold words in total: {len(pf.unique(allb))}  "
                                       "(KEY_TERMS + MASTER_TERMS + EXTRA_HIGHLIGHT_TERMS, duplicates removed)")

    # ---------------------------------------------------------------- profiles
    def switch_profile(self, name):
        if name == self.current:
            return
        pf.save_profile(self.current, self.fields())       # keep edits of the old one
        data = pf.load_profile(name)
        if data is None:
            messagebox.showerror("Lockline Live", f"Could not read profile {name!r}.", parent=self.root)
            self.profile_var.set(self.current)
            return
        self.current = name
        pf.set_last_profile(name)
        self.fill(data)
        self.profile_var.set(name)
        self._say(f"Loaded profile “{name}”.")

    def save_as(self):
        name = simpledialog.askstring("Save profile", "Profile name (e.g. Cotiviti interview):",
                                      parent=self.root)
        if not name or not name.strip():
            return
        name = name.strip()[:60]
        if name in pf.list_profiles() and not messagebox.askyesno(
                "Lockline Live", f"Replace the profile “{name}”?", parent=self.root):
            return
        pf.save_profile(name, self.fields())
        self.current = name
        self._refresh_profiles()
        self._say(f"Saved profile “{name}”.", C["ok"])

    def delete_profile(self):
        name = self.current
        if not messagebox.askyesno("Lockline Live", f"Delete the profile “{name}”?", parent=self.root):
            return
        pf.delete_profile(name)
        names = pf.list_profiles()
        if not names:
            pf.save_profile(DEFAULT_NAME, pf.default_profile())
            names = pf.list_profiles()
        self.current = names[0]
        pf.set_last_profile(self.current)
        self._refresh_profiles()
        self.fill(pf.load_profile(self.current) or pf.default_profile())
        self._say(f"Deleted “{name}”.")

    # ---------------------------------------------------------------- key
    def _toggle_show(self):
        self.key_entry.configure(show="" if self.show_var.get() else "•")

    def test_key(self):
        if self._testing:
            return
        key = self.key_var.get().strip()
        if not key:
            self.key_msg.configure(text="Enter your AssemblyAI API key first.", fg=C["err"])
            return
        f = self.fields()
        self._testing = True
        self.test_btn.configure(state="disabled")
        self.key_msg.configure(text="Testing with AssemblyAI…", fg=C["warn"])
        threading.Thread(target=lambda: self._test_q.put(
            pf.check_api_key(key, f["model"], f["mode"])), daemon=True).start()

    def _poll_test(self):
        try:
            ok, msg = self._test_q.get_nowait()
            self._testing = False
            self.test_btn.configure(state="normal")
            self.key_msg.configure(text=("✓ " if ok else "✗ ") + msg, fg=C["ok"] if ok else C["err"])
        except queue.Empty:
            pass
        except tk.TclError:
            return
        try:
            if self.root.winfo_exists():
                self.root.after(150, self._poll_test)
        except tk.TclError:
            pass

    # ---------------------------------------------------------------- actions
    def _say(self, text, color=None):
        self.msg.configure(text=text, fg=color or C["dim"])

    def copy_prompt(self):
        text = read_chatgpt_prompt()
        if not text:
            self._say("chatgpt_prompt.md is missing.", C["err"])
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._say("ChatGPT prompt copied - paste it into ChatGPT, fill in MY INPUT, "
                  "then paste the 4 blocks here.", C["ok"])

    def start(self):
        f = self.fields()
        errors, warnings, parsed = pf.validate(f)
        key = self.key_var.get().strip()
        if not key:
            errors["api_key"].append("Enter your AssemblyAI API key.")
        first_bad = None
        for name, note in self.notes.items():
            lines = [("✗ " + m, C["err"]) for m in errors[name]] + \
                    [("! " + m, C["warn"]) for m in warnings[name]]
            note.configure(text="\n".join(l for l, _ in lines),
                           fg=lines[0][1] if lines else C["err"])
            if errors[name] and first_bad is None:
                first_bad = self.boxes[name]
        if errors["api_key"]:
            self.key_msg.configure(text="✗ " + errors["api_key"][0], fg=C["err"])
            first_bad = first_bad or self.key_entry
        if pf.has_errors(errors):
            self._say("Fix the items marked ✗ and press Start again.", C["err"])
            self._scroll_to(first_bad)
            return
        stored = pf.save_api_key(key)
        pf.save_profile(self.current, f)
        self.result = pf.build_settings(parsed, f, key)
        if not stored:
            self._say("Note: Windows Credential Manager unavailable - key kept for this session only.",
                      C["warn"])
        self.root.after(10, self._close)

    def _close(self):
        """Cancel every pending timer, then destroy the window."""
        try:
            for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(job)
        except tk.TclError:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def _scroll_to(self, widget):
        if widget is None:
            return
        try:
            self.root.update_idletasks()
            y = widget.winfo_rooty() - self.form.winfo_rooty()
            total = max(1, self.form.winfo_height())
            self.canvas.yview_moveto(max(0.0, (y - 60) / total))
            widget.focus_set()
        except tk.TclError:
            pass

    def cancel(self):
        try:
            pf.save_profile(self.current, self.fields())     # keep what was typed
        except Exception:
            pass
        self.result = None
        self._close()

    def run(self):
        """Show the window; returns the settings object, or None if closed."""
        self.root.mainloop()
        try:
            self.root.unbind_all("<MouseWheel>")
        except tk.TclError:
            pass
        return self.result
