"""
Offline tests for read-along (yellow word where the user is reading aloud).
No audio, no AssemblyAI, no network: transcript words go through on_turn and the
user's "voice" goes through on_read_turn, exactly like the two live sessions.

    .venv\\Scripts\\python.exe test_read_along.py
"""

import os
import socket
import sys
import tempfile
import threading
import time

os.environ["LOCKLINE_DATA_DIR"] = tempfile.mkdtemp(prefix="lockline_read_")
os.environ["LOCKLINE_NO_KEYRING"] = "1"


def _no_network(*a, **k):
    raise AssertionError("test tried to open a network connection")


socket.create_connection = _no_network
socket.socket.connect = _no_network

import live_sdk                                  # noqa: E402
import live_box                                  # noqa: E402
import profiles as pf                            # noqa: E402
from reading_tracker import ReadingTracker, norm_word, same_word   # noqa: E402

live_sdk.PAUSE_GAP_SECONDS = 9999
REAL_START = live_box.CaptionBox.start
live_box.CaptionBox.start = lambda self: None    # never connect to AssemblyAI

failures = []
TEXT = ("Welcome everyone. Today we will discuss how we built a retrieval system with LangGraph "
        "and vLLM on Kubernetes. First we chunk the documents and store embeddings in a vector "
        "database. Then a reranker sorts the results before the model writes the answer. Finally "
        "we evaluate everything with RAGAS and watch latency in Grafana.")
WORDS = TEXT.split()


def check(cond, msg):
    print(("  PASS  " if cond else "  FAIL  ") + msg)
    if not cond:
        failures.append(msg)


def core(i):
    return WORDS[i].strip(".,")


def new_tracker(echo=0.0, now=100.0):
    clock = [now]
    tr = ReadingTracker(echo_seconds=echo, clock=lambda: clock[0])
    for i, w in enumerate(WORDS):
        tr.add_word(i, w, t=0.0)
    return tr, clock


def say(tr, turn, text, end=True):
    """Speak word by word like AssemblyAI partials; return the list of positions visited."""
    seen, words = [], []
    for w in text.split():
        words.append(w)
        tr.hear(turn, words)
        seen.append(tr.pos)
    if end:
        tr.hear(turn, words, end_of_turn=True)
    return seen


def test_tracker():
    print("\n--- tracker rules ---")
    check(norm_word("LangGraph,") == "langgraph" and norm_word("GPT-4o") == "gpt4o" and norm_word("...") == "",
          "word normalization")
    check(same_word("models", "model") and same_word("reranking", "reranker") and not same_word("cat", "car"),
          "fuzzy word match (plural, near spelling) but not different short words")
    check(not same_word("interview", "internet") and not same_word("model", "mode") is False,
          "different words with a short shared start don't match")
    check(not any(same_word(x, y) for x, y in [("cache", "catch"), ("data", "date"), ("node", "note"),
                                                ("latency", "legacy"), ("test", "text")]),
          "similar-looking different words are not confused")

    tr, _ = new_tracker()
    seen = say(tr, 1, "today we will discuss how we built a retrieval system")
    check(core(tr.pos) == "system", f"reading on: yellow at 'system' ({core(tr.pos)})")
    moves = [p for p in seen if p is not None]
    check(moves == sorted(moves) and len(set(moves)) >= 8, "moves forward word by word while reading")

    say(tr, 2, "hmm let me think about my lunch order")
    check(core(tr.pos) == "system", "off-text talk is ignored (stays on 'system')")

    say(tr, 3, "then a reranker sorts the results")
    check(core(tr.pos) == "results", f"skip ahead: follows to 'results' ({core(tr.pos)})")

    tr2, _ = new_tracker()
    say(tr2, 1, "today we will discuss how we built")
    p = tr2.pos
    say(tr2, 2, "the")
    check(tr2.pos == p or tr2.pos - p <= 3, "one common word never causes a far jump")

    tr3, _ = new_tracker()
    say(tr3, 1, "then a reranker sorts the results before the model writes")
    check(core(tr3.pos) == "writes", "lock-on in the middle of the text")
    say(tr3, 2, "results before the model")
    check(core(tr3.pos) == "model", f"re-read a little back (3+ words) ({core(tr3.pos)})")
    say(tr3, 3, "with langgraph")
    check(core(tr3.pos) == "model", "far back needs a strong match: 2 words don't move it")
    say(tr3, 4, "built a retrieval system with langgraph")
    check(core(tr3.pos) == "LangGraph", f"far back with a strong match moves ({core(tr3.pos)})")

    tr4, _ = new_tracker()
    say(tr4, 1, "built a retrieval system with lang graph")
    check(core(tr4.pos) == "LangGraph", "'lang graph' matches LangGraph")
    say(tr4, 2, "and vellum on kubernetes")
    check(core(tr4.pos) == "Kubernetes", "a misheard word (vellum ~ vLLM) doesn't break tracking")

    tr5, _ = new_tracker()
    say(tr5, 1, "first we chunk the", end=False)
    say(tr5, 2, "documents and store")
    check(core(tr5.pos) == "store", "tracking continues across mic turns")

    clock = [10.0]
    tr6 = ReadingTracker(echo_seconds=1.5, clock=lambda: clock[0])
    for i, w in enumerate(WORDS[:30]):
        tr6.add_word(i, w, t=0.0)
    for i, w in enumerate(WORDS[30:], 30):
        tr6.add_word(i, w, t=9.5)                 # appeared 0.5 s ago (speaker still talking)
    say(tr6, 1, "finally we evaluate everything with ragas")
    check(tr6.pos is None, "echo: words that just appeared are ignored")
    clock[0] = 20.0
    say(tr6, 2, "finally we evaluate everything with ragas and watch")
    check(core(tr6.pos) == "watch", "same words are followed once they are older than the echo window")

    # grey live words (not final yet) are followed too, and the place survives finalizing
    clock8 = [0.0]
    tr8 = ReadingTracker(echo_seconds=1.5, clock=lambda: clock8[0])
    live_text = "I will integrate the email provider through APIs as soon as the email arrives".split()
    tr8.set_live([(f"lv{k}", w) for k, w in enumerate(live_text[:6])])
    clock8[0] = 1.0
    tr8.set_live([(f"lv{k}", w) for k, w in enumerate(live_text)])      # more words arrive
    clock8[0] = 3.0
    say(tr8, 1, "i will integrate the email provider", end=False)
    check(tr8.current_key() == "lv5", f"follows grey live words ({tr8.current_key()})")
    clock8[0] = 3.1
    tr8.set_live([(f"lv{k}", w) for k, w in enumerate(live_text + ["right", "now"])])
    clock8[0] = 3.3
    say(tr8, 1, "i will integrate the email provider right now", end=False)
    check(tr8.current_key() == "lv5", f"live words newer than the echo window are not used yet ({tr8.current_key()})")
    clock8[0] = 4.0
    say(tr8, 1, "i will integrate the email provider through apis as soon", end=False)
    check(tr8.current_key() == "lv9", f"keeps following as older live words qualify ({tr8.current_key()})")
    for k, w in enumerate(live_text):                                   # the turn ends: words final
        tr8.add_word(f"rw{k}", w, t=4.1)
    tr8.set_live([])
    check(tr8.current_key() == "rw9", f"yellow stays on the same word when it turns final ({tr8.current_key()})")
    check(all(w.t <= 1.0 for w in tr8.words), "final words keep the time they first appeared (grey)")

    tr7 = ReadingTracker(window=10, echo_seconds=0, clock=lambda: 1.0)
    dropped = []
    for i, w in enumerate(WORDS[:25]):
        dropped += tr7.add_word(i, w, t=0.0)
    check(len(tr7.words) == 10 and dropped == list(range(15)), "window keeps the newest words, returns dropped keys")
    tr7.reset()
    check(tr7.words == [] and tr7.pos is None, "reset clears everything")


def settings(read_along=True):
    f = pf.default_profile()
    f.update(read_along="1" if read_along else "0")
    _, _, p = pf.validate(f)
    s = pf.build_settings(p, f, "fake-key-not-real")
    s.BOLD_SPACY = False
    return s


def pump(box, n=3):
    for _ in range(n):
        box.pump()
        box.root.update()


def feed_transcript(box, text, turn=0):
    box.on_turn({"turn_order": turn, "end_of_turn": True,
                 "words": [{"text": w, "word_is_final": True} for w in text.split()]})
    pump(box)


def mic(box, turn, text, end=True):
    words = []
    for w in text.split():
        words.append(w)
        box.on_read_turn({"turn_order": turn, "end_of_turn": False,
                          "words": [{"text": x, "word_is_final": False} for x in words]})
        pump(box, 1)
    if end:
        box.on_read_turn({"turn_order": turn, "end_of_turn": True,
                          "words": [{"text": x, "word_is_final": True} for x in words]})
        pump(box, 1)


def yellow(box):
    r = box.text.tag_ranges("reading")
    return [box.text.get(a, b) for a, b in zip(r[0::2], r[1::2])]


def close(box):
    root = box.root
    box.close()
    t0 = time.time()
    while time.time() - t0 < 3:
        try:
            root.update()
        except Exception:
            break
        time.sleep(0.02)


def test_box():
    print("\n--- caption box ---")
    s = settings(True)
    check(s.READ_ALONG is True, "setting READ_ALONG from the profile")
    box = live_box.CaptionBox(s, on_setup=lambda: None)
    box.tracker.echo_seconds = 0          # this test feeds words instantly
    box.root.update()
    check(box.tracker is not None and box.mic_status.winfo_ismapped(), "read-along on: tracker + 🎤 indicator")
    box.ui_q.put(("mic", "🎤 Read-along", "#3CCB5A"))
    pump(box, 1)
    check(box.mic_status.cget("text") == "🎤 Read-along", "mic status shown in the top bar")

    feed_transcript(box, TEXT)
    check(len(box.read_words) == len(WORDS), f"every shown word is tracked ({len(box.read_words)})")
    before = box.text.get("1.0", box._ins())
    mic(box, 1, "today we will discuss how we built a retrieval system with langgraph")
    check(yellow(box) == ["LangGraph"], f"yellow word is 'LangGraph' ({yellow(box)})")
    check(box.text.get("1.0", box._ins()) == before, "transcript text is unchanged by read-along")
    r = box.text.tag_ranges("bold")
    bolded = [box.text.get(a, b) for a, b in zip(r[0::2], r[1::2])]
    check("LangGraph" in bolded, "the yellow word keeps its bold")

    mic(box, 2, "sorry wait what was that")
    check(yellow(box) == ["LangGraph"], "talking off-text keeps the yellow word")
    mic(box, 3, "then a reranker sorts the results before")
    check(yellow(box) == ["before"], f"jump ahead follows ({yellow(box)})")

    feed_transcript(box, "Next question is about caching with Redis.", turn=1)
    check(yellow(box) == ["before"], "new transcript text keeps arriving; yellow word stays")
    mic(box, 4, "next question is about caching")
    check(yellow(box) == ["caching"], f"follows into the newest text ({yellow(box)})")
    check(len(box.text.tag_ranges("reading")) == 2, "only one word is yellow")

    # continuous speech: every word stays grey (not final) until the speaker pauses
    live_words = "So the plan is to publish every email to Kafka and then extract attachments".split()
    for n in range(1, len(live_words) + 1):
        box.on_turn({"turn_order": 9, "end_of_turn": False,
                     "words": [{"text": w, "word_is_final": False} for w in live_words[:n]]})
        pump(box, 1)
    before = box.text.get("1.0", box._ins())
    mic(box, 6, "so the plan is to publish every email to kafka", end=False)
    check(yellow(box) == ["Kafka"], f"yellow follows grey live words ({yellow(box)})")
    check("live" in box.text.tag_names(box.text.tag_ranges("reading")[0]), "the yellow word is a grey live word")
    box.on_turn({"turn_order": 9, "end_of_turn": False,          # live text redrawn (same words)
                 "words": [{"text": w, "word_is_final": False} for w in live_words]})
    pump(box, 1)
    check(yellow(box) == ["Kafka"], "yellow survives the live text being redrawn")
    box.on_turn({"turn_order": 9, "end_of_turn": True,
                 "words": [{"text": w, "word_is_final": True} for w in live_words]})
    pump(box, 2)
    check(yellow(box) == ["Kafka"] and "live" not in box.text.tag_names(box.text.tag_ranges("reading")[0]),
          f"yellow stays on 'Kafka' when the words turn final ({yellow(box)})")
    mic(box, 7, "and then extract attachments")
    check(yellow(box) == ["attachments"], f"keeps following after finalizing ({yellow(box)})")
    check(" ".join(live_words) in box.text.get("1.0", box._ins()),
          "transcript text unchanged by following live words")

    box.clear()
    pump(box, 1)
    check(yellow(box) == [] and not box.read_words and box.tracker.pos is None, "Clear resets read-along")
    feed_transcript(box, TEXT, turn=2)
    mic(box, 5, "finally we evaluate everything")
    check(yellow(box) == ["everything"], "works again after Clear")
    close(box)

    box2 = live_box.CaptionBox(settings(False))
    box2.root.update()
    check(box2.tracker is None and not box2.mic_status.winfo_ismapped(), "read-along off: no tracker, no 🎤")
    feed_transcript(box2, TEXT)
    box2.on_read_turn({"turn_order": 0, "end_of_turn": True, "words": [{"text": "today"}]})
    pump(box2, 1)
    check(yellow(box2) == [] and not box2.read_words, "read-along off: nothing highlighted")
    close(box2)


def test_threads():
    print("\n--- sessions ---")
    started = []
    orig_run, orig_mic = live_box.CaptionBox.run, live_box.CaptionBox.run_mic
    live_box.CaptionBox.run = lambda self: started.append("main")
    live_box.CaptionBox.run_mic = lambda self, stop: started.append("mic")
    try:
        for on in (True, False):
            started.clear()
            box = live_box.CaptionBox(settings(on))
            REAL_START(box)
            time.sleep(0.3)
            check(sorted(started) == (["main", "mic"] if on else ["main"]),
                  f"read-along {'on' if on else 'off'}: sessions started {sorted(started)}")
            close(box)
    finally:
        live_box.CaptionBox.run, live_box.CaptionBox.run_mic = orig_run, orig_mic

    # closing waits (briefly) for both sessions to disconnect, so a quick restart
    # doesn't hit AssemblyAI's "Too many concurrent sessions"
    ended = []

    def session(self, stop=None):
        (stop or self.stop_event).wait(5)
        time.sleep(0.4)                       # disconnect handshake
        ended.append("mic" if stop is not None else "main")
    live_box.CaptionBox.run, live_box.CaptionBox.run_mic = session, session
    try:
        box = live_box.CaptionBox(settings(True))
        REAL_START(box)
        time.sleep(0.2)
        box.close()
        box.root.mainloop()                   # returns once _destroy has run
        check(sorted(ended) == ["main", "mic"], f"close waits for both sessions to end ({ended})")

        release = threading.Event()

        def stuck(self, stop=None):
            release.wait(30)
        live_box.CaptionBox.run, live_box.CaptionBox.run_mic = stuck, stuck
        box = live_box.CaptionBox(settings(True))
        REAL_START(box)
        t0 = time.monotonic()
        box.close()
        box.root.mainloop()
        took = time.monotonic() - t0
        check(took < 4.5, f"a stuck session never blocks close for long ({took:.1f}s)")
        check(box in live_box._FINISHING,
              "a box whose session is still finishing stays referenced from the UI thread")
        release.set(); box.worker.join(5); box.mic_worker.join(5)   # those sessions end
        b3 = live_box.CaptionBox(settings(False))
        b3.close(); b3.root.mainloop()
        check(box not in live_box._FINISHING, "it is dropped once its sessions ended")
    finally:
        live_box.CaptionBox.run, live_box.CaptionBox.run_mic = orig_run, orig_mic
    test_busy_retry()
    test_loopback_open_retry()


def test_loopback_open_retry():
    """Windows sometimes refuses to start the speaker loopback for a moment; it is retried."""
    import live_sdk
    opens, terminated = [], []

    class FakeStream:
        def start_stream(self): pass
        def stop_stream(self): pass
        def close(self): pass

    def fake_pyaudio(fail_times):
        class FakePA:
            def __init__(self): pass
            def open(self, **k):
                opens.append(1)
                if len(opens) <= fail_times:
                    raise OSError(-9999, "Unanticipated host error")
                return FakeStream()
            def terminate(self): terminated.append(1)
        return FakePA

    real_pa, real_find, real_sleep = live_sdk.pyaudio.PyAudio, live_sdk.find_loopback, live_sdk.time.sleep
    live_sdk.find_loopback = lambda a: {"defaultSampleRate": 16000, "maxInputChannels": 1,
                                        "index": 0, "name": "Fake speakers"}
    live_sdk.time.sleep = lambda s: None
    import io, contextlib
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            live_sdk.pyaudio.PyAudio = fake_pyaudio(2)
            g = live_sdk.computer_audio_stream(); next(g); g.close()
        check(len(opens) == 3 and len(terminated) == 3,
              f"speaker capture: refused twice, opened on the 3rd try, all released ({len(opens)}, {len(terminated)})")
        opens.clear(); terminated.clear()
        live_sdk.pyaudio.PyAudio = fake_pyaudio(99)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                next(live_sdk.computer_audio_stream())
            raised = False
        except OSError:
            raised = True
        check(raised and len(opens) == 5 and len(terminated) == 5,
              f"speaker capture: gives up after 5 tries and reports the error ({len(opens)})")
    finally:
        live_sdk.pyaudio.PyAudio, live_sdk.find_loopback = real_pa, real_find
        live_sdk.time.sleep = real_sleep


def test_busy_retry():
    """AssemblyAI 'Too many concurrent sessions' is retried; other errors are not."""
    import threading
    connects = []

    def fake_client(errors):
        class FakeClient:
            def __init__(self, *a, **k): self.h = {}
            def on(self, ev, fn): self.h[ev] = fn
            def connect(self, p):
                connects.append(p)
                err = errors.pop(0) if errors else None
                if err:
                    self.h[live_box.RealTimeEvents.Error](self, err)
                else:
                    self.h[live_box.RealTimeEvents.Begin](self, None)
            def stream(self, it): pass
            def disconnect(self, **k): pass
        return FakeClient

    def drain(box):
        msgs = []
        while not box.ui_q.empty():
            msgs.append(box.ui_q.get())
        return msgs

    real_client, real_waits = live_box.RealTimeTranscriber, live_box.CaptionBox.BUSY_RETRY_WAITS
    live_box.CaptionBox.BUSY_RETRY_WAITS = (0.05, 0.05, 0.05)
    box = live_box.CaptionBox(settings(True))
    box.cfg.microphone_stream = lambda name=None: iter(())
    try:
        busy = "Unauthorized Connection: Too many concurrent sessions (code=1008)"
        for kind, run in (("mic", lambda: box.run_mic(threading.Event())),
                          ("status", lambda: (setattr(box, "stop_event", threading.Event()), box.run()))):
            drain(box); connects.clear()
            live_box.RealTimeTranscriber = fake_client([busy, busy, None])
            run()
            msgs = [m for m in drain(box) if m[0] == kind]
            check(len(connects) == 3, f"{kind}: busy refusal retried until it connects ({len(connects)} tries)")
            check(any("retrying" in m[1] for m in msgs) and msgs[-1][1] in ("● Live", "🎤 Read-along"),
                  f"{kind}: shows ⏳ retrying, then Live ({[m[1] for m in msgs]})")
            check(not any("⚠" in m[1] for m in msgs), f"{kind}: no red error while retrying")

        drain(box); connects.clear()
        live_box.RealTimeTranscriber = fake_client([busy] * 10)
        box.run_mic(threading.Event())
        msgs = [m[1] for m in drain(box) if m[0] == "mic"]
        check(len(connects) == 4 and "⚠" in msgs[-1], f"gives up after the last retry and shows the error ({len(connects)})")

        drain(box); connects.clear()
        live_box.RealTimeTranscriber = fake_client(["Invalid API key"])
        box.run_mic(threading.Event())
        msgs = [m[1] for m in drain(box) if m[0] == "mic"]
        check(len(connects) == 1 and msgs == ["🎤 ⚠ Invalid API key"], f"other errors are not retried ({msgs})")

        # Windows refusing to start the sound device is retried too
        drain(box); connects.clear()
        fails = [2]

        class DeviceBusyClient(fake_client([])):
            def stream(self, it):
                if fails[0]:
                    fails[0] -= 1
                    raise OSError(-9999, "Unanticipated host error")
        live_box.RealTimeTranscriber = DeviceBusyClient
        box.stop_event = threading.Event()
        box.run()
        msgs = [m[1] for m in drain(box) if m[0] == "status"]
        check(len(connects) == 3 and any("Audio device busy" in m for m in msgs) and msgs[-1] == "● Live",
              f"sound device refused twice: retried, then Live ({msgs})")

        live_box.CaptionBox.BUSY_RETRY_WAITS = (30,)
        connects.clear()
        live_box.RealTimeTranscriber = fake_client([busy, None])
        stop = threading.Event()
        t = threading.Thread(target=box.run_mic, args=(stop,)); t.start()
        time.sleep(0.3); t0 = time.monotonic(); stop.set(); t.join(5)
        check(not t.is_alive() and time.monotonic() - t0 < 1 and len(connects) == 1,
              "closing during a retry wait stops at once")
    finally:
        live_box.RealTimeTranscriber, live_box.CaptionBox.BUSY_RETRY_WAITS = real_client, real_waits
        close(box)


def test_profile_and_setup():
    print("\n--- profile + setup screen ---")
    f = pf.default_profile()
    check(f["read_along"] == "0", "read-along is off by default")
    f["read_along"] = "1"
    pf.save_profile("Reading", f)
    check(pf.load_profile("Reading")["read_along"] == "1", "read-along saved in the profile")
    import setup_window
    win = setup_window.SetupWindow()
    win.root.update()
    check(win.read_var.get() is True, "setup checkbox shows the saved choice")
    win.read_var.set(False)
    check(win.fields()["read_along"] == "0", "unticking the checkbox turns it off")
    win.read_var.set(True)
    win.key_var.set("fake-key-not-real")
    win.start()
    t0 = time.time()
    while time.time() - t0 < 3 and win.result is None:
        try:
            win.root.update()
        except Exception:
            break
        time.sleep(0.02)
    check(win.result is not None and win.result.READ_ALONG is True, "Start passes READ_ALONG to the box")


def test_microphone_choice():
    print("\n--- microphone choice ---")
    ch = pf.microphone_choices()
    check(ch[0] == ("", pf.DEFAULT_MIC_LABEL), "first choice is the Windows default microphone")
    names = [v for v, _ in ch[1:]]
    check(any("Microphone Array" in n for n in names), f"laptop mic is offered ({names})")
    ch2 = pf.microphone_choices("Old USB Mic")
    check(ch2[-1] == ("Old USB Mic", "Old USB Mic  (not connected)"), "a saved mic that's unplugged is kept")
    f = pf.default_profile()
    check(f["mic"] == "", "default profile uses the Windows default mic")
    laptop = next(n for n in names if "Microphone Array" in n)
    f.update(mic=laptop, read_along="1")
    pf.save_profile("LaptopMic", f)
    check(pf.load_profile("LaptopMic")["mic"] == laptop, "mic choice saved in the profile")
    _, _, p = pf.validate(f)
    st = pf.build_settings(p, f, "fake-key-not-real")
    check(st.MIC_DEVICE == laptop, "settings carry MIC_DEVICE")
    got = []
    st.microphone_stream = lambda name=None: (got.append(name), iter(()))[1]
    st.BOLD_SPACY = False
    box = live_box.CaptionBox(st)
    import threading
    params = {}

    class FakeClient:                  # stands in for AssemblyAI: records what the box sends
        def __init__(self, *a, **k): pass
        def on(self, *a): pass
        def connect(self, p): params["p"] = p
        def stream(self, it): list(it)
        def disconnect(self, **k): pass
    real_client = live_box.RealTimeTranscriber
    live_box.RealTimeTranscriber = FakeClient
    try:
        box.run_mic(threading.Event())
    finally:
        live_box.RealTimeTranscriber = real_client
    check(got == [laptop], f"read-along session opens the chosen laptop mic ({got})")
    pp = params.get("p")
    check(pp is not None and pp.keyterms_prompt == st.KEY_TERMS and pp.speech_model == st.SPEECH_MODEL,
          "read-along session uses the same model and key terms")
    close(box)
    import setup_window
    pf.set_last_profile("LaptopMic")
    win = setup_window.SetupWindow()
    win.root.update()
    check(win.mic_var.get() == laptop and win.fields()["mic"] == laptop, "setup dropdown shows the saved laptop mic")
    win.mic_var.set(pf.DEFAULT_MIC_LABEL)
    check(win.fields()["mic"] == "", "choosing 'Windows default microphone' clears it")
    win._close()


def main():
    print("=== Read-along tests (offline) ===")
    test_tracker()
    test_box()
    test_threads()
    test_profile_and_setup()
    test_microphone_choice()
    print()
    if failures:
        print(f"{len(failures)} FAILED:")
        for f in failures:
            print("  - " + f)
        sys.exit(1)
    print("ALL PASSED")


if __name__ == "__main__":
    main()
