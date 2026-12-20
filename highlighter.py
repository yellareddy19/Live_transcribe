"""
Local, offline helpers that decide which words to bold in the caption box.

    TermMatcher  - finds words/phrases from a fixed highlight list (fast, pure Python).
    SpacyWorker  - background thread running spaCy (en_core_web_sm) on finished
                   sentences to find other important words (entities, acronyms,
                   CamelCase, letter+digit tokens).

Nothing here touches Tkinter or the network. Results are character offsets
(start, end) inside the text that was given, so the UI can style them.
"""

import queue
import re
import threading
import time

TOKEN_RE = re.compile(r"[A-Za-z0-9]+")

FILLER = {
    "um", "umm", "uh", "uhh", "uhm", "hmm", "hm", "mm", "mhm", "er", "erm", "ah", "oh",
    "like", "okay", "ok", "so", "basically", "actually", "literally", "yeah", "yep",
    "yes", "no", "right", "well", "just", "really", "kind", "sort", "anyway", "alright",
}

STOPWORDS = {
    # pronouns
    "i", "me", "my", "mine", "myself", "we", "us", "our", "ours", "ourselves", "you",
    "your", "yours", "yourself", "yourselves", "he", "him", "his", "himself", "she",
    "her", "hers", "herself", "it", "its", "itself", "they", "them", "their", "theirs",
    "themselves", "this", "that", "these", "those", "who", "whom", "whose", "which",
    "what", "someone", "something", "anyone", "anything", "everyone", "everything",
    # common function words
    "a", "an", "the", "and", "or", "but", "if", "then", "else", "than", "because",
    "as", "until", "while", "of", "at", "by", "for", "with", "about", "against",
    "between", "into", "through", "during", "before", "after", "above", "below",
    "to", "from", "up", "down", "in", "out", "on", "off", "over", "under", "again",
    "further", "once", "here", "there", "when", "where", "why", "how", "all", "any",
    "both", "each", "few", "more", "most", "other", "some", "such", "nor", "not",
    "only", "own", "same", "too", "very", "can", "will", "would", "should", "could",
    "might", "must", "shall", "may", "do", "does", "did", "doing", "done", "be",
    "been", "being", "am", "is", "are", "was", "were", "have", "has", "had", "having",
    "get", "got", "go", "going", "gonna", "wanna", "also", "now", "even", "still",
    "let", "lets", "s", "t", "don", "didn", "doesn", "isn", "wasn", "aren", "won",
    "thing", "things", "stuff", "lot", "lots", "way", "one", "ones", "yeah",
}

ENTITY_LABELS = {"ORG", "PRODUCT", "PERSON", "GPE", "LOC", "NORP", "FAC", "EVENT",
                 "WORK_OF_ART", "LAW", "LANGUAGE"}

_NUMBER_RE = re.compile(r"[\d.,%:/\-+x]+")
_STRIP = ".,!?;:'\"()[]{}<>`“”‘’…"


def norm_tokens(text):
    return [m.group(0).lower() for m in TOKEN_RE.finditer(text)]


def is_skippable(word, extra_stop=frozenset()):
    """True for words that must never be bolded."""
    w = word.strip(_STRIP)
    low = w.lower()
    if sum(ch.isalnum() for ch in w) <= 1:          # single letters, punctuation
        return True
    if low in FILLER or low in STOPWORDS or low in extra_stop:
        return True
    if _NUMBER_RE.fullmatch(low):                   # standalone numbers
        return True
    return False


def is_technical(word):
    """Acronyms, CamelCase and letter+digit tokens (GPT-4, p99, BM25, vLLM)."""
    w = word.strip(_STRIP)
    letters = sum(ch.isalpha() for ch in w)
    if letters == 0:
        return False
    if any(ch.isdigit() for ch in w):                               # GPT-4, p99, 8B
        return True
    caps = w[:-1] if len(w) > 2 and w.endswith("s") else w        # plural: SLOs, APIs
    if sum(ch.isalpha() for ch in caps) >= 2 and caps.upper() == caps:   # KEDA, CI/CD
        return True
    return bool(re.search(r"[a-z][A-Z]", w))                       # vLLM, PyTorch


class TermMatcher:
    """Case-insensitive, punctuation-insensitive phrase matcher for the highlight list."""

    def __init__(self, terms):
        self._index = {}
        seen = set()
        for term in terms:
            toks = tuple(norm_tokens(term))
            if not toks or toks in seen:
                continue
            if len(toks) == 1 and is_skippable(toks[0]):
                continue
            seen.add(toks)
            self._index.setdefault(toks[0], []).append(toks)
        for lst in self._index.values():
            lst.sort(key=len, reverse=True)
        self.size = len(seen)

    @staticmethod
    def _eq(word, term_word, last):
        if word == term_word:
            return True
        # simple plural on the last word: LLMs -> LLM, agents -> agent
        return (last and len(term_word) >= 2 and word.endswith("s")
                and word[:-1] == term_word and term_word.isalpha())

    def _candidates(self, word):
        cands = list(self._index.get(word, ()))
        if word.endswith("s") and len(word) > 2:
            cands += [c for c in self._index.get(word[:-1], ()) if len(c) == 1]
        cands.sort(key=len, reverse=True)
        return cands

    def find(self, text):
        """Return [(start, end), ...] character spans of highlight terms in text."""
        toks = [(m.group(0).lower(), m.start(), m.end()) for m in TOKEN_RE.finditer(text)]
        out, i, n = [], 0, len(toks)
        while i < n:
            best = 0
            for cand in self._candidates(toks[i][0]):
                size = len(cand)
                if i + size > n:
                    continue
                if not all(self._eq(toks[i + j][0], cand[j], j == size - 1)
                           for j in range(size)):
                    continue
                gaps_ok = all(
                    len(gap) <= 3 and "\n" not in gap
                    for gap in (text[toks[i + j][2]:toks[i + j + 1][1]] for j in range(size - 1))
                )
                if gaps_ok:
                    best = size
                    break
            if best:
                out.append((toks[i][1], toks[i + best - 1][2]))
                i += best
            else:
                i += 1
        return out


def find_important(nlp, text, matcher=None, extra_stop=frozenset()):
    """spaCy pass over one finished sentence -> sorted, merged [(start, end), ...]."""
    doc = nlp(text)
    spans = list(matcher.find(text)) if matcher else []

    def keep(tok):
        return not (tok.is_punct or tok.is_space or is_skippable(tok.text, extra_stop))

    # 1. named entities (companies, products, people, places): bold the runs of
    #    meaningful tokens; stopwords/filler inside an entity split the run.
    for ent in doc.ents:
        if ent.label_ not in ENTITY_LABELS:
            continue
        run = []
        for tok in list(ent) + [None]:
            ok = tok is not None and (keep(tok) or (run and tok.like_num))
            if ok:
                run.append(tok)
                continue
            while run and not keep(run[-1]):           # drop trailing numbers
                run.pop()
            if run:
                spans.append((run[0].idx, run[-1].idx + len(run[-1].text)))
            run = []

    # 2. technical-looking tokens
    for tok in doc:
        if keep(tok) and is_technical(tok.text):
            spans.append((tok.idx, tok.idx + len(tok.text)))

    return merge_spans(spans)


def merge_spans(spans):
    merged = []
    for s, e in sorted(spans):
        if e <= s:
            continue
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


class SpacyWorker:
    """Runs spaCy on its own thread. submit() never blocks; poll .results."""

    def __init__(self, matcher=None, model="en_core_web_sm", max_pending=300):
        self.matcher = matcher
        self.model = model
        self.jobs = queue.Queue(maxsize=max_pending)
        self.results = queue.Queue()
        self.state = "loading"          # "loading" | "ready" | "failed"
        self.error = None
        self.delay = 0.0                # test hook: pretend spaCy is slow
        self._thread = threading.Thread(target=self._run, daemon=True, name="spacy-bold")

    def start(self):
        self._thread.start()
        return self

    def submit(self, gen, job, text):
        if self.state == "failed":
            return False
        try:
            self.jobs.put_nowait((gen, job, text))
            return True
        except queue.Full:              # styling only: drop rather than block
            return False

    def stop(self):
        try:
            self.jobs.put_nowait(None)
        except queue.Full:
            pass

    def _load(self):
        import spacy                    # offline: loads the installed model package
        return spacy.load(self.model, exclude=["parser", "lemmatizer"])

    def _run(self):
        nlp, extra_stop = None, frozenset()
        try:
            nlp = self._load()
            extra_stop = frozenset(w.lower() for w in nlp.Defaults.stop_words)
            self.state = "ready"
        except Exception as ex:         # spaCy missing/broken: box keeps working
            self.error = f"{type(ex).__name__}: {ex}"
            self.state = "failed"
            print(f"[live_box] spaCy bolding is off ({self.error})")
        while True:
            item = self.jobs.get()
            if item is None:
                break
            gen, job, text = item
            spans = None
            if nlp is not None:
                try:
                    if self.delay:
                        time.sleep(self.delay)
                    spans = find_important(nlp, text, self.matcher, extra_stop)
                except Exception as ex:
                    self.error = f"{type(ex).__name__}: {ex}"
            self.results.put((gen, job, spans))
