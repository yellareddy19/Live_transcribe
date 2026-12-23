"""Offline checks for the audio converter and the locked-word picker (no Tk, no network).

    .venv\\Scripts\\python.exe test_audio.py
"""
import numpy as np

import live_sdk
from live_sdk import Resampler, new_locked_words

FAILS = []


def check(ok, what):
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        FAILS.append(what)


def tone(freq, rate, seconds=1.0, channels=1, amp=8000):
    t = np.arange(int(rate * seconds)) / rate
    x = (amp * np.sin(2 * np.pi * freq * t)).astype(np.int16)
    return np.repeat(x[:, None], channels, axis=1).reshape(-1) if channels > 1 else x


def run_chunks(rs, pcm, chunk):
    return np.frombuffer(b"".join(rs.process(pcm[i:i + chunk].tobytes())
                                  for i in range(0, len(pcm), chunk)), dtype=np.int16)


def rms(x):
    x = x[len(x) // 10:].astype(np.float64)        # skip the filter's start-up
    return float(np.sqrt(np.mean(x * x)))


def old_convert(pcm, rate):                         # what the app did before (no filter)
    n_out = int(len(pcm) * 16000 / rate)
    return np.interp(np.linspace(0, len(pcm) - 1, n_out), np.arange(len(pcm)), pcm)


print("Resampler")
for rate in (48000, 44100):
    chunk = int(rate * 0.05)
    speech = run_chunks(Resampler(rate, 1), tone(1000, rate), chunk)
    check(abs(rms(speech) / rms(tone(1000, rate)) - 1) < 0.02, f"{rate}: 1 kHz passes unchanged")
    check(abs(len(speech) - 16000) <= 2, f"{rate}: 1 s in -> 16000 samples out ({len(speech)})")
    high = run_chunks(Resampler(rate, 1), tone(12000, rate), chunk)
    db = 20 * np.log10(rms(tone(12000, rate)) / max(rms(high), 1e-9))
    check(db > 40, f"{rate}: 12 kHz removed ({'fully silent' if db > 120 else f'{db:.0f} dB down'})")
    before = 20 * np.log10(rms(tone(12000, rate)) / max(rms(old_convert(tone(12000, rate), rate)), 1e-9))
    print(f"         (the old converter folded it into the speech band, only {before:.0f} dB down)")

pcm = tone(440, 48000, 0.7)
one = run_chunks(Resampler(48000, 1), pcm, len(pcm))
many = run_chunks(Resampler(48000, 1), pcm, 2400)
odd = run_chunks(Resampler(48000, 1), pcm, 1013)
check(np.array_equal(one, many) and np.array_equal(one, odd), "chunk size does not change the output")

st = run_chunks(Resampler(48000, 2), tone(1000, 48000, channels=2), 4800)
check(abs(rms(st) / rms(tone(1000, 48000)) - 1) < 0.02 and abs(len(st) - 16000) <= 2,
      "stereo 48 kHz -> mono 16 kHz")
raw = tone(1000, 16000).tobytes()
check(Resampler(16000, 1).process(raw) == raw, "16 kHz mono passes through untouched")
check(len(live_sdk._to_16k_mono(tone(1000, 48000).tobytes(), 1, 48000)) == 32000,
      "_to_16k_mono still converts a whole buffer")
check(live_sdk.SILENCE_WAIT * 16000 * 2 == len(np.zeros(int(16000 * live_sdk.SILENCE_WAIT),
                                                        np.int16).tobytes()),
      "silence filler is as long as the wait")

print("new_locked_words")


def ev(words):
    return {"words": [{"text": t, "start": s, "end": e} for t, s, e in words]}


# words shown so far: "I have five hundred"
w1 = [("I", 0, 100), ("have", 120, 300), ("five", 320, 600), ("hundred", 620, 900)]
new, done, end = new_locked_words(ev(w1), [w[0] for w in w1], 0, None)
check(new == ["I", "have", "five", "hundred"] and done == 4 and end == 900, "first words shown")
# final turn groups "five hundred" as "500": only "dollars" is new
w2 = [("I", 0, 100), ("have", 120, 300), ("500", 320, 900), ("dollars", 920, 1300)]
new, done, end = new_locked_words(ev(w2), [w[0] for w in w2], done, end)
check(new == ["dollars"], f"regrouped words not repeated, next word not skipped ({new})")
# a word split in two ("everyday" -> "every day") does not repeat either
w3 = [("every", 0, 200), ("day", 210, 400)]
new, done, end = new_locked_words(ev([("everyday", 0, 400)]), ["everyday"], 0, None)
new, done, end = new_locked_words(ev(w3 + [("again", 420, 700)]), ["every", "day", "again"], done, end)
check(new == ["again"], f"split word not repeated ({new})")
# a word that starts a little before the last one ended is still new
new, done, end = new_locked_words(ev([("the", 0, 300)]), ["the"], 0, None)
new, done, end = new_locked_words(ev([("the", 0, 300), ("cat", 260, 600)]), ["the", "cat"], done, end)
check(new == ["cat"], "slightly overlapping next word is shown")
# no times (or all zero): counts words exactly like before
plain = {"words": [{"text": t} for t in "a b c".split()]}
check(new_locked_words(plain, ["a", "b", "c"], 1, None) == (["b", "c"], 3, None), "no times: counts")
zeros = ev([("a", 0, 0), ("b", 0, 0)])
check(new_locked_words(zeros, ["a", "b"], 1, 50)[0] == ["b"], "all-zero times: counts")
check(new_locked_words({"words": []}, [], 0, None) == ([], 0, None), "nothing locked yet")

print()
print("FAILED: " + "; ".join(FAILS) if FAILS else "All audio / word tests passed ✅")
raise SystemExit(1 if FAILS else 0)
