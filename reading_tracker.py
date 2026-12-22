"""
Read-along tracker: works out which transcript word the user is reading aloud.

The caption box feeds it every transcript word it shows (add_word) and, from a
second AssemblyAI session on the microphone, what the user is saying (hear). It
matches the last few spoken words against the transcript with fuzzy matching:

- reading on      -> the position moves word by word
- off-text speech -> nothing matches, the position stays
- skipping ahead  -> moves once 2-3 words in a row match the new place
- re-reading      -> small backward moves need a strong match
- echo            -> words that appeared on screen in the last `echo_seconds`
                     are ignored (the speaker's own voice heard by the mic)

Pure Python, no Tk, no network. Keys are opaque (the box uses Tk mark names).
"""

import re
import time
from collections import namedtuple
from difflib import SequenceMatcher

from highlighter import FILLER, STOPWORDS

_TOKEN = re.compile(r"[a-z0-9]+")
COMMON = STOPWORDS | FILLER

Word = namedtuple("Word", "key norm t")


def norm_word(text):
    """'LangGraph,' -> 'langgraph';  'GPT-4o' -> 'gpt4o';  '...' -> ''."""
    return "".join(_TOKEN.findall(text.lower()))


def same_word(a, b):
    """Fuzzy equality for one spoken word vs one transcript word."""
    if not a or not b:
        return False
    if a == b:
        return True
    la, lb = len(a), len(b)
    if min(la, lb) >= 3 and abs(la - lb) <= 2 and (a.startswith(b) or b.startswith(a)):
        return True                                   # model / models, run / running-ish
    common = 0
    for x, y in zip(a, b):
        if x != y:
            break
        common += 1
    if common >= 6 and common >= 0.75 * min(la, lb):
        return True                                   # same stem: reranker / reranking
    if min(la, lb) >= 6 and abs(la - lb) <= 3 and a[0] == b[0]:   # long words: small typos
        return SequenceMatcher(None, a, b).ratio() >= 0.75
    return False


class ReadingTracker:
    TAIL = 5              # spoken words compared each time
    BACK = 12             # re-read within this many words needs 3 matching words, further back 4
    AHEAD = 400           # how far ahead a jump may move

    def __init__(self, window=600, echo_seconds=1.5, clock=time.monotonic):
        self.window = window
        self.echo_seconds = echo_seconds
        self.clock = clock
        self.reset()

    def reset(self):
        self.words = []          # Word(key, norm, t) in transcript order (final words)
        self.live = []           # Word(...) of the grey live words after them (replaced often)
        self.pos = None          # index into self.words + self.live of the current word
        self.heard = []          # normalized words of finished mic turns (recent)
        self.turn = None         # current mic turn id
        self.turn_words = []     # normalized words of the current mic turn
        self._last_tail = None

    # ------------------------------------------------------------ transcript
    def add_word(self, key, text, t=None):
        """Add one transcript word. Returns keys dropped from the window."""
        n = norm_word(text)
        if not n:
            return []
        t = self.clock() if t is None else t
        if self.live and same_word(n, self.live[0].norm):
            # a grey live word became final: same place, keep when it first appeared
            t = min(t, self.live.pop(0).t)
        self.words.append(Word(key, n, t))
        dropped = []
        extra = len(self.words) - self.window
        if extra > 0:
            dropped = [w.key for w in self.words[:extra]]
            del self.words[:extra]
            if self.pos is not None:
                self.pos = self.pos - extra if self.pos >= extra else None
        return dropped

    def set_live(self, items):
        """Replace the grey live words (after the final ones) with `items` = [(key, text)].
        A word keeps its first-seen time while it stays the same at the same place."""
        now = self.clock()
        old, new = self.live, []
        for key, text in items:
            n = norm_word(text)
            if not n:
                continue
            i = len(new)
            t = old[i].t if i < len(old) and old[i].norm == n else now
            new.append(Word(key, n, t))
        self.live = new
        total = len(self.words) + len(new)
        if self.pos is not None and self.pos >= total:
            self.pos = total - 1 if total else None

    def all_words(self):
        return self.words + self.live

    def current_key(self):
        return None if self.pos is None else self.all_words()[self.pos].key

    # ------------------------------------------------------------ microphone
    def hear(self, turn, words, end_of_turn=False):
        """Feed the user's current mic turn (all its words so far).
        Returns the new current key if the position moved, else None."""
        norms = [n for n in (norm_word(w) for w in words) if n]
        if turn != self.turn:
            if self.turn_words:
                self.heard = (self.heard + self.turn_words)[-self.TAIL * 2:]
            self.turn, self.turn_words = turn, []
        self.turn_words = norms
        tail = (self.heard + self.turn_words)[-self.TAIL:]
        if end_of_turn:
            self.heard = (self.heard + self.turn_words)[-self.TAIL * 2:]
            self.turn, self.turn_words = None, []
        if not tail or tail == self._last_tail:
            return None
        self._last_tail = tail
        seq = self.all_words()
        j = self._best_position(tail, seq)
        if j is None or j == self.pos:
            return None
        self.pos = j
        return seq[j].key

    # ------------------------------------------------------------ matching
    def _score(self, tail, j, w):
        """Align the spoken tail backwards against the transcript `w` ending at j.
        Returns (matched words, matched content words). tail[-1] must match w[j]."""
        matched = content = 0
        k = j
        i = len(tail) - 1
        while i >= 0 and k >= 0:
            if same_word(tail[i], w[k].norm):
                matched += 1
                content += tail[i] not in COMMON
                i -= 1
                k -= 1
            elif i >= 1 and tail[i - 1] + tail[i] == w[k].norm:      # "lang graph" -> LangGraph
                matched += 2
                content += 1
                i -= 2
                k -= 1
            elif i == len(tail) - 1:
                return 0, 0                                         # last spoken word must match
            elif k >= 1 and same_word(tail[i], w[k - 1].norm):     # one transcript word skipped
                k -= 1
            else:
                i -= 1                                              # extra spoken word (mumble)
        return matched, content

    def _best_position(self, tail, seq):
        if not seq:
            return None
        now = self.clock()
        start = -1 if self.pos is None else self.pos
        lo = 0
        hi = len(seq) if self.pos is None else min(len(seq), self.pos + self.AHEAD)
        last = tail[-1]
        best = None
        for j in range(lo, hi):
            wj = seq[j]
            if now - wj.t < self.echo_seconds:
                break                                  # newer words: could be the speaker's echo
            if not (same_word(last, wj.norm) or
                    (len(tail) >= 2 and tail[-2] + last == wj.norm)):
                continue
            score, content = self._score(tail, j, seq)
            if not score:
                continue
            dist = j - start
            if not self._acceptable(dist, score, content, len(tail)):
                continue
            rank = (score, content, dist > 0, -abs(dist))    # best match, then forward, then nearest
            if best is None or rank > best[0]:
                best = (rank, j)
        return None if best is None else best[1]

    def _acceptable(self, dist, score, content, n_tail):
        if dist == 0:
            return False
        if self.pos is None:                        # first lock-on: need real evidence
            return score >= 2 and content >= 1 or score >= 1 and content >= 1 and n_tail == 1 and dist <= 3
        if 0 < dist <= 3:                           # reading on: the next few words
            return score >= 2 or content >= 1 or dist == 1
        if dist > 3:                                # jumped ahead
            return score >= 3 or (score >= 2 and content >= 2)
        if dist >= -self.BACK:                      # re-reading a little back
            return score >= 3 and content >= 1
        return score >= 4 and content >= 2          # went far back: strong match only
