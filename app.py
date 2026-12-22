"""
Lockline Live - desktop app entry point.

    Setup screen (key, profile, model, mode, audio, theme, 4 paste boxes)
        -> Start -> caption box (same as live_box.py)
        -> ⚙ in the caption box -> back to the setup screen;  ✕ quits.

Run from source:   .venv\\Scripts\\python.exe app.py      (or double-click run_app.bat)
Packaged:          LocklineLive.exe (built by build\\build.ps1)
"""

import os
import sys

APP_NAME = "Lockline Live"


def _run_in_project_venv():
    """From source: restart with this folder's .venv Python (it has spaCy etc.)."""
    if getattr(sys, "frozen", False):
        return
    here = os.path.dirname(os.path.abspath(__file__))
    venv = os.path.join(here, ".venv")
    py = os.path.join(venv, "Scripts", "python.exe")
    if os.environ.get("LIVE_BOX_IN_VENV") or not os.path.exists(py):
        return
    if os.path.normcase(os.path.abspath(sys.prefix)) == os.path.normcase(venv):
        return
    import subprocess
    print("[lockline] starting with the project's .venv Python (spaCy included)")
    env = dict(os.environ, LIVE_BOX_IN_VENV="1")
    try:
        code = subprocess.call([py, os.path.abspath(__file__), *sys.argv[1:]], env=env)
    except KeyboardInterrupt:
        code = 0
    sys.exit(code)


def _log_to_file_if_no_console():
    """The packaged app has no console: send messages to a log file instead.
    (Nothing in the app ever prints the API key.)"""
    if sys.stdout is not None and sys.stderr is not None:
        return
    base = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
    try:
        os.makedirs(base, exist_ok=True)
        log = open(os.path.join(base, "lockline.log"), "w", encoding="utf-8", buffering=1)
    except OSError:
        log = open(os.devnull, "w")
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


def main():
    _log_to_file_if_no_console()
    import live_box                    # sets DPI awareness before any window exists
    from setup_window import SetupWindow

    selftest = os.environ.get("LOCKLINE_SELFTEST")   # path of a JSON report (build check only)
    report = {"frozen": bool(getattr(sys, "frozen", False))}

    while True:
        win = SetupWindow()
        if selftest:                   # press Start automatically
            report["setup_shown"] = True
            win.root.after(1500, win.start)
        settings = win.run()
        if settings is None:           # setup window closed
            break
        back = {"setup": False}
        box = live_box.CaptionBox(settings, on_setup=lambda: back.update(setup=True))
        if selftest:
            def _check(box=box):
                report.update(status=box.status.cget("text"),
                              spacy=box.nlp_worker.state if box.nlp_worker else None,
                              spacy_error=str(getattr(box.nlp_worker, "error", "") or ""),
                              highlight_terms=len(settings.HIGHLIGHT_TERMS),
                              model=settings.SPEECH_MODEL, mode=settings.MODE,
                              topic=settings.TOPIC_PROMPT[:70], key_terms=len(settings.KEY_TERMS),
                              read_along=getattr(settings, "READ_ALONG", False),
                              mic_device=getattr(settings, "MIC_DEVICE", ""),
                              mic_status=box.mic_status.cget("text"))
                t = box.text
                r = t.tag_ranges("bold")
                report.update(text=t.get("1.0", box._ins()).strip(),
                              bold=[t.get(a, b) for a, b in zip(r[0::2], r[1::2])])
                box.close()
            box.root.after(int(os.environ.get("LOCKLINE_SELFTEST_SECONDS", "10")) * 1000, _check)
        box.root.mainloop()
        if selftest:
            import json
            with open(selftest, "w", encoding="utf-8") as fh:
                json.dump(report, fh)
            break
        if not back["setup"]:          # ✕ / Esc: quit the app
            break


if __name__ == "__main__":
    _run_in_project_venv()
    main()
