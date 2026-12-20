"""
Offline tests for the caption box bolding. No audio, no AssemblyAI, no network.

    python test_bolding.py              full test (spaCy installed)
    python test_bolding.py --no-spacy   same box with spaCy made unavailable

Words are fed one at a time through CaptionBox.on_turn -> queue -> pump, exactly
like live AssemblyAI events.
"""

import os
import re
import socket
import sys
import time

NO_SPACY = "--no-spacy" in sys.argv
if NO_SPACY:
    sys.modules["spacy"] = None              # makes "import spacy" fail

os.environ.setdefault("ASSEMBLYAI_API_KEY", "test-key-not-real")


def _no_network(*a, **k):
    raise AssertionError("test tried to open a network connection")


socket.create_connection = _no_network
socket.socket.connect = _no_network

import live_sdk as cfg                       # noqa: E402
import live_box                              # noqa: E402

cfg.PAUSE_GAP_SECONDS = 9999                 # pause breaks are tested in test_scroll_pause.py

live_box.CaptionBox.start = lambda self: None    # never connect to AssemblyAI

S1 = "I built a LangGraph orchestrator and served Llama 3.1 8B with vLLM on EKS."
S2 = "We used hybrid BM25 search in OpenSearch with RRF fusion and evaluated it with RAGAS."
S3 = "Um, so basically the team at PayPal used Kubernetes and KEDA autoscaling."

MUST_BOLD = {
    S1: ["LangGraph", "Llama", "3.1", "8B", "vLLM", "EKS"],
    S2: ["BM25", "OpenSearch", "RRF", "RAGAS"],
    S3: ["PayPal", "Kubernetes", "KEDA", "autoscaling"],
}
NEVER_BOLD = {
    S1: ["I", "built", "a", "and", "served", "with", "on"],
    S2: ["We", "used", "search", "in", "with", "and", "evaluated", "it"],
    S3: ["Um", "so", "basically", "the", "team", "at", "used", "and"],
}

failures = []


def check(cond, msg):
    print(("  PASS  " if cond else "  FAIL  ") + msg)
    if not cond:
        failures.append(msg)


def tick(box, n=1):
    for _ in range(n):
        box.pump()
        box.root.update()


def speak(box, sentence, turn, end_turn=True):
    """Simulate AssemblyAI: each word first appears live, then locks."""
    words = sentence.split()
    for i in range(1, len(words) + 1):
        ev = {"turn_order": turn, "end_of_turn": False,
              "words": [{"text": w, "word_is_final": j < i - 1}
                        for j, w in enumerate(words[:i])]}
        box.on_turn(ev)
        tick(box)
    if end_turn:
        box.on_turn({"turn_order": turn, "end_of_turn": True,
                     "words": [{"text": w, "word_is_final": True} for w in words]})
        tick(box)


def wait_spacy(box, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        tick(box)
        w = box.nlp_worker
        if w is None or (w.state != "loading" and not box.pending):
            return True
        time.sleep(0.03)
    return False


def content(box):
    return box.text.get("1.0", box._ins())


def bold_offsets(box):
    t, chars = box.text, set()
    r = t.tag_ranges("bold")
    for a, b in zip(r[0::2], r[1::2]):
        s = int(t.count("1.0", a, "chars")[0]) if t.compare(a, ">", "1.0") else 0
        e = int(t.count("1.0", b, "chars")[0])
        chars.update(range(s, e))
    return chars


def word_status(box, line_text):
    """{word: bold?} for words of one line (bold = every letter/digit is bold)."""
    full, bold = content(box), bold_offsets(box)
    base = full.find(line_text)
    out = {}
    for m in re.finditer(r"\S+", line_text):
        core = m.group(0).strip(".,!?;:")
        start = base + m.start() + m.group(0).find(core)
        idx = [start + k for k, ch in enumerate(core) if ch.isalnum()]
        out.setdefault(core, []).append(bool(idx) and all(i in bold for i in idx))
    return out


def assert_sentence(box, sentence, tag):
    st = word_status(box, sentence)
    for w in MUST_BOLD[sentence]:
        check(w in st and all(st[w]), f"{tag}: '{w}' is bold")
    for w in NEVER_BOLD[sentence]:
        check(w in st and not any(st[w]), f"{tag}: '{w}' is NOT bold")
    extra = sorted({w for w, v in st.items() if any(v)} - set(MUST_BOLD[sentence]))
    print(f"        other bold words: {extra or 'none'}")


def main():
    print(f"\n=== Caption box bolding tests ({'spaCy DISABLED' if NO_SPACY else 'spaCy on'}) ===")

    # ---- key terms limits / startup check ----
    kt = cfg.KEY_TERMS
    check(len(kt) <= 100, f"KEY_TERMS count {len(kt)} <= 100")
    check(max(map(len, kt)) <= 50, f"longest key term {max(map(len, kt))} <= 50 chars")
    check(len({t.lower() for t in kt}) == len(kt), "KEY_TERMS has no duplicates")
    check(set(kt) <= set(cfg.MASTER_TERMS), "every key term comes from the master list")
    for bad, why in [(["x"] * 2, "duplicate"), (["a" * 51], "too long"),
                     ([f"t{i}" for i in range(101)], "too many")]:
        check(bool(cfg.check_key_terms(bad)), f"key-term check reports {why}")
        try:
            cfg.require_valid_key_terms(bad)
            check(False, f"terminal start-up check stops on {why}")
        except SystemExit as ex:
            check("KEY_TERMS" in str(ex), f"terminal start-up check stops on {why}")
    check(cfg.check_key_terms(cfg.KEY_TERMS) == [], "current KEY_TERMS pass the check")

    box = live_box.CaptionBox()
    tick(box, 3)
    if box.nlp_worker and not NO_SPACY:
        wait_spacy(box)
        check(box.nlp_worker.state == "ready", f"spaCy loaded ({box.nlp_worker.error or 'ok'})")
        box.nlp_worker.delay = 0.4           # slow spaCy: results land while text keeps arriving
    print(f"        highlight terms loaded: {box.matcher.size}")

    # ---- known terms are bold the moment they appear (before spaCy) ----
    speak(box, S1, 0)
    st = word_status(box, S1)
    check(all(st["vLLM"]) and all(st["LangGraph"]) and all(st["EKS"]),
          "known terms bold immediately (before spaCy answers)")
    check(all(st["Llama"]) and all(st["3.1"]) and all(st["8B"]),
          "multi-word 'Llama 3.1 8B' bold once all words arrived")
    speak(box, S2, 1)                        # spaCy for S1 still pending while S2 arrives
    speak(box, S3, 2)
    check(wait_spacy(box), "all spaCy jobs finished")

    check(content(box) == f"{S1}\n{S2}\n{S3}\n", "transcript text is exactly what was spoken")
    assert_sentence(box, S1, "S1")
    assert_sentence(box, S2, "S2")
    assert_sentence(box, S3, "S3")
    check(not [m for m in box.text.mark_names() if m.startswith("sj")], "no leftover sentence marks")

    # ---- spaCy finds important words that are NOT on the highlight list ----
    if not NO_SPACY:
        s4 = "Okay so we met Satya Nadella at Microsoft in Seattle about GPT-5 and p99 SLOs."
        unlisted = ["Satya", "Nadella", "Microsoft", "Seattle", "GPT-5", "p99", "SLOs"]
        assert not any(box.matcher.find(w) for w in ["Satya", "Microsoft", "Seattle", "SLOs"])
        speak(box, s4, 10)
        st = word_status(box, s4)
        check(not any(all(st[w]) for w in ["Satya", "Microsoft", "Seattle"]),
              "S4: unlisted words not bold before the sentence is analysed")
        speak(box, "and then we kept talking for a while.", 11)   # more text while spaCy works
        wait_spacy(box)
        st = word_status(box, s4)
        for w in unlisted:
            check(all(st[w]), f"S4 (spaCy): '{w}' is bold")
        for w in ["Okay", "so", "we", "met", "at", "in", "about", "and"]:
            check(not any(st[w]), f"S4 (spaCy): '{w}' is NOT bold")
        st5 = word_status(box, "and then we kept talking for a while.")
        check(not any(any(v) for v in st5.values()), "following plain sentence has no bold")

    # ---- font size ----
    box.zoom(4)
    check(box.bold_font.cget("size") == box.font_obj.cget("size") == 20, "bold follows A+ (size 20)")
    box.zoom(-4)

    # ---- Clear in the middle of a sentence cancels pending bolding ----
    if box.nlp_worker and box.nlp_worker.state == "ready":
        box.nlp_worker.delay = 0.8
        speak(box, S1, 3)                    # sentence queued for spaCy...
        speak(box, "We used hybrid BM25", 4, end_turn=False)   # ...and one half-spoken
        check(bool(box.pending), "spaCy job pending before Clear")
    box.clear()
    check(not box.pending and content(box) == "", "Clear empties text and pending jobs")
    plain = "hello there my good friend we are talking about lunch today."
    speak(box, plain, 5)
    wait_spacy(box)
    time.sleep(1.0)
    tick(box, 5)
    check(not bold_offsets(box), "no stale bold after Clear (old results discarded)")
    check(content(box) == plain + "\n", "text after Clear is correct")
    speak(box, S3, 6)
    wait_spacy(box)
    assert_sentence(box, S3, "after Clear")

    # ---- spaCy unavailable ----
    if NO_SPACY:
        check(box.nlp_worker is not None and box.nlp_worker.state == "failed",
              "spaCy marked unavailable, box keeps running")
        check(not box.pending, "no jobs queued when spaCy is unavailable")

    # ---- colour themes + opposite-colour bold ----
    def bold_colors():
        t = box.text
        return (t.tag_cget("bold", "foreground").upper(), t.tag_cget("bold", "background").upper())

    check(box.text.cget("fg").upper() == "#FFFFFF" and bold_colors() == ("#7CC8FF", ""),
          "dark theme: white text, bold words light blue, no background")
    box.cycle_theme()
    check(box.text.cget("bg").upper() == "#FFFFFF" and box.text.cget("fg") == "#000000"
          and abs(box.root.attributes("-alpha") - 0.88) < 0.01,
          "🎨 light theme: see-through white, black text")
    check(bold_colors() == ("#1E90FF", ""), "light theme: bold words blue, no background")
    box.cycle_theme()
    check(box.text.cget("fg").upper() == "#FFFFFF" and bold_colors() == ("#7CC8FF", ""),
          "🎨 back to dark theme (bold light blue)")
    names = box.text.tag_names()
    check(names.index("bold") > names.index("live"),
          "bold blue wins over grey live colour")

    box.close()
    t0 = time.time()
    while time.time() - t0 < 0.8:            # let close() finish destroying the window
        try:
            box.root.update()
        except Exception:
            break
        time.sleep(0.02)
    try:
        box.root.winfo_exists()
        check(False, "✕ close destroys the window")
    except Exception:
        check(True, "✕ close destroys the window")

    # ---- method 1 switched off: spaCy still bolds highlight-list terms it finds ----
    if not NO_SPACY:
        cfg.BOLD_KNOWN_TERMS = False
        box2 = live_box.CaptionBox()
        wait_spacy(box2)
        speak(box2, S2, 0)
        st = word_status(box2, S2)
        check(not any(all(st[w]) for w in ["OpenSearch", "RAGAS"]),
              "known-terms OFF: nothing bold before spaCy")
        wait_spacy(box2)
        assert_sentence(box2, S2, "known-terms OFF, spaCy only")
        box2._destroy()
        cfg.BOLD_KNOWN_TERMS = True

    print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
