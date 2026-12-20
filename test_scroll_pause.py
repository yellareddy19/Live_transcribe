"""
Offline tests for auto-scroll (1 line at a time, 2 empty lines kept below the text)
and the pause break (no words for 8 s -> next text starts 2 line breaks lower).

    python test_scroll_pause.py
"""

import os
import socket
import sys
import time

os.environ.setdefault("ASSEMBLYAI_API_KEY", "test-key-not-real")


def _no_network(*a, **k):
    raise AssertionError("test tried to open a network connection")


socket.create_connection = _no_network
socket.socket.connect = _no_network

import live_sdk as cfg                       # noqa: E402
import live_box                              # noqa: E402

live_box.CaptionBox.start = lambda self: None

failures = []


def check(cond, msg):
    print(("  PASS  " if cond else "  FAIL  ") + msg)
    if not cond:
        failures.append(msg)


def tick(box):
    box.pump()
    box.root.update()


def feed_turn(box, words, turn, end=True, per_word=None, start=1):
    for i in range(start, len(words) + 1):
        box.on_turn({"turn_order": turn, "end_of_turn": False,
                     "words": [{"text": w, "word_is_final": j < i - 1}
                               for j, w in enumerate(words[:i])]})
        tick(box)
        if per_word:
            per_word()
    if end:
        box.on_turn({"turn_order": turn, "end_of_turn": True,
                     "words": [{"text": w, "word_is_final": True} for w in words]})
        tick(box)
        if per_word:
            per_word()


def geometry_info(box):
    t = box.text
    lh = box._line_h()
    bottom = t.winfo_height() - live_box.PADY
    visible = max(1, (bottom - live_box.PADY) // lh)
    info = t.dlineinfo(box._ins())
    top_line = int(t.count("1.0", "@0,0", "displaylines")[0] or 0) \
        if t.compare("@0,0", ">", "1.0") else 0
    return lh, bottom, visible, info, top_line


WORDS = ("So in my last project I built a LangGraph orchestrator with MCP tools and we "
         "served Llama 3.1 8B with vLLM on EKS and the latency was really good overall.").split()


def scroll_test(height_px, zoom=0):
    box = live_box.CaptionBox()
    box.root.geometry(f"{int(760 * box.scale)}x{height_px}")
    if zoom:
        box.zoom(zoom)
    box.root.update()
    lh, bottom, visible, _, _ = geometry_info(box)
    keep = min(live_box.KEEP_FREE_LINES, max(0, visible - 1))
    stats = {"steps": [], "worst_free": 99.0, "hidden": 0}
    last_top = [0]

    def measure():
        _, bottom, _, info, top = geometry_info(box)
        if info is None:
            stats["hidden"] += 1
        else:
            stats["worst_free"] = min(stats["worst_free"], (bottom - (info[1] + info[3])) / lh)
        stats["steps"].append(top - last_top[0])
        last_top[0] = top

    for turn in range(8):
        feed_turn(box, WORDS, turn, per_word=measure)
    moves = [s for s in stats["steps"] if s]
    tag = f"box {height_px}px{' A+' * (zoom // 2)} ({visible} lines)"
    check(stats["hidden"] == 0, f"{tag}: newest text always visible")
    check(bool(moves), f"{tag}: it scrolls as text grows")
    check(all(s == 1 for s in moves), f"{tag}: every scroll is exactly 1 line "
          f"(saw {sorted(set(moves))})")
    check(stats["worst_free"] >= keep - 0.34,
          f"{tag}: >= {keep} empty lines kept below text (worst {stats['worst_free']:.2f})")
    box._destroy()


class _Wheel:
    def __init__(self, delta):
        self.delta = delta


def newest_row(box):
    """Line number (1 = top line of the box) where the newest text line sits."""
    t = box.text
    t.update_idletasks()
    ins = box._ins()
    info = t.dlineinfo(ins)
    if info is None:
        return None
    # independent check: count the display lines whose top is above the newest line
    row, y = 1, t.dlineinfo("@0,0")[1]
    idx = t.index("@0,0")
    while t.compare(idx, "<", f"{ins} linestart") or \
            (t.dlineinfo(idx) and t.dlineinfo(idx)[1] < info[1]):
        nxt = t.index(f"{idx} +1 display lines")
        if nxt == idx or t.dlineinfo(nxt) is None:
            break
        if t.dlineinfo(nxt)[1] > info[1]:
            break
        idx, row = nxt, row + 1
    return row


def wheel(box, delta, times):
    for _ in range(times):
        box._on_wheel(_Wheel(delta))
        box.root.update()


def wheel_tests(scale):
    for height, label in ((int(270 * scale), "default box"), (int(400 * scale), "tall box"),
                          (int(200 * scale), "short box"), (int(650 * scale), "very tall box"),
                          (int(600 * scale), "enlarged later")):
        box = live_box.CaptionBox()
        start_h = int(270 * scale) if label == "enlarged later" else height
        box.root.geometry(f"{int(760 * scale)}x{start_h}")
        box.root.update()
        for i in range(30):
            box.ui_q.put(("add", f"Line {i}: we talked about LangGraph agents and vLLM on EKS."))
            box.ui_q.put(("add", "\n"))
        tick(box)
        if label == "enlarged later":                        # user drags the box bigger
            box.root.geometry(f"{int(900 * scale)}x{height}")
            box.root.update()
            box.root.update()
        visible = box._visible_lines()
        want = max(1, min(live_box.NEWEST_LINE_ROW, visible - live_box.KEEP_FREE_LINES))
        if label == "default box":
            check(want == 5, "default box: target is line 5")
        tag = f"{label} ({visible} lines)"

        wheel(box, 30, 600)                                  # touchpad: many tiny swipes up
        check(box.text.yview()[0] == 0.0 and not box.follow,
              f"{tag}: touchpad swipes scroll all the way to the first line")
        # boxes with room for line 5 + 2 empty lines must hit line 5 exactly; smaller
        # boxes keep 2 empty lines (±1 line, since lines with bold words are taller)
        ok_rows = {want} if want == live_box.NEWEST_LINE_ROW else {want - 1, want}
        wheel(box, -30, 600)                                 # touchpad all the way down
        check(newest_row(box) in ok_rows,
              f"{tag}: scrolled fully down -> newest line on line {want} (got {newest_row(box)})")
        check(box.follow, f"{tag}: auto-follow resumes at the bottom")
        wheel(box, 120, 100)                                 # mouse wheel all the way up
        check(box.text.yview()[0] == 0.0, f"{tag}: mouse wheel scrolls to the first line")
        wheel(box, -120, 100)
        check(newest_row(box) in ok_rows, f"{tag}: mouse wheel fully down -> line {want}")
        wheel(box, 120, 3)
        box.resume_follow()                                  # End key / "⤓ Live"
        box.root.update()
        row = newest_row(box)
        check(row is not None and row >= want, f"{tag}: End/⤓ Live shows newest line (line {row})")
        box._destroy()


def main():
    print("\n=== Auto-scroll tests ===")
    probe = live_box.CaptionBox()
    s = probe.scale
    probe._destroy()
    for h in (int(270 * s), int(200 * s), int(150 * s), int(400 * s)):
        scroll_test(h)
    scroll_test(int(270 * s), zoom=6)

    # burst: many lines arrive at once
    box = live_box.CaptionBox()
    box.root.update()
    for n in range(15):
        box.ui_q.put(("add", " ".join(WORDS)))
        box.ui_q.put(("add", "\n"))
    tick(box)
    lh, bottom, visible, info, _ = geometry_info(box)
    check(info is not None and bottom - (info[1] + info[3]) >= 2 * lh - lh / 3,
          "burst of 15 lines at once: newest text visible with 2 empty lines below")

    # scrolled back -> auto-follow resumes after FOLLOW_RESUME_SECONDS
    box.follow = False
    box.live_btn.pack(side="right")
    box._last_wheel = time.monotonic() - live_box.FOLLOW_RESUME_SECONDS - 1
    tick(box)
    check(box.follow, f"scrolled back: follows live text again after {live_box.FOLLOW_RESUME_SECONDS}s")
    box._destroy()

    print("\n=== Mouse wheel / touchpad tests ===")
    wheel_tests(s)

    print("\n=== Pause break tests ===")
    check(cfg.PAUSE_GAP_SECONDS == 8 and cfg.PAUSE_LINE_BREAKS == 2, "settings: 8 s, 2 line breaks")
    box = live_box.CaptionBox()
    box.root.update()
    a = "Tell me about your last project.".split()
    b = "Sure I built a LangGraph agent on EKS.".split()
    c = "And then we scaled it with KEDA.".split()
    feed_turn(box, a, 0)
    box.last_words_at -= 5                                   # short pause: no break
    feed_turn(box, b, 1)
    check(box.text.get("1.0", box._ins()) == " ".join(a) + "\n" + " ".join(b) + "\n",
          "5 s pause: no extra break")
    box.last_words_at -= 9                                   # 9 s silence
    feed_turn(box, c, 2)
    txt = box.text.get("1.0", box._ins())
    check(txt.endswith(" ".join(b) + "\n\n" + " ".join(c) + "\n"),
          "9 s silence after a finished turn: 2 line breaks (one empty line)")

    # silence in the middle of a turn (speaker stopped, turn not closed yet)
    d1, d2 = "We also used OpenSearch".split(), "for hybrid search later on".split()
    feed_turn(box, d1, 3, end=False)
    box.last_words_at -= 9
    feed_turn(box, d1 + d2, 3, start=len(d1) + 1)     # turn continues after the silence
    txt = box.text.get("1.0", box._ins())
    check(txt.endswith("We also used OpenSearch\n\nfor hybrid search later on\n"),
          "9 s silence mid-turn: 2 line breaks, no leading space, pre-pause word stays above")

    # silence counts only when there is no transcript: steady speech never breaks
    n_before = txt.count("\n\n")
    for turn in range(4, 8):
        feed_turn(box, c, turn)
    check(box.text.get("1.0", box._ins()).count("\n\n") == n_before,
          "continuous speech: no pause breaks added")

    # first words after Clear: no breaks at the top
    box.clear()
    box.last_words_at -= 30
    feed_turn(box, a, 9)
    check(box.text.get("1.0", box._ins()) == " ".join(a) + "\n", "after Clear: no breaks at the top")

    # bold still lands on the right words after a break
    box.last_words_at -= 9
    feed_turn(box, b, 10)
    t = box.text
    r = t.tag_ranges("bold")
    bolded = [t.get(x, y) for x, y in zip(r[0::2], r[1::2])]
    check("LangGraph" in bolded and "EKS" in bolded, f"bold correct after a break ({bolded})")
    box._destroy()

    print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
