"""
Lockline Live: everything behind the setup screen, with no Tk code here.

- parse_terms() / parse_prompt(): turn what the user pasted into clean values
- validate(): per-box errors and warnings (AssemblyAI limits for KEY_TERMS)
- build_settings(): the settings object CaptionBox reads (same names as live_sdk.py)
- profiles: JSON files in %APPDATA%\\Lockline Live\\profiles (never the API key)
- API key: Windows Credential Manager through keyring (never written to a file)
- check_api_key(): opens one AssemblyAI session to test the key (no audio sent)
"""

import json
import os
import re
import threading
import types

import live_sdk

APP_NAME = "Lockline Live"
KEYRING_SERVICE = APP_NAME
KEYRING_USER = "assemblyai_api_key"

# (value, label shown in the dropdown)
MODELS = [
    ("assemblyai-stt-3-7-realtime-agent", "assemblyai-stt-3-7-realtime-agent  (recommended)"),
    ("assemblyai-stt-3-7-realtime", "assemblyai-stt-3-7-realtime  (meetings, cheaper)"),
]
MODES = [
    ("max_accuracy", "max_accuracy  (most accurate)"),
    ("balanced", "balanced"),
    ("min_latency", "min_latency  (fastest)"),
]
DEFAULT_MIC_LABEL = "Windows default microphone"


def microphone_choices(saved=""):
    """(value, label) list for the Microphone dropdown; keeps a saved mic that is
    not connected right now so the profile choice isn't lost."""
    names = live_sdk.list_microphones()
    choices = [("", DEFAULT_MIC_LABEL)] + [(n, n) for n in names]
    if saved and saved not in names:
        choices.append((saved, saved + "  (not connected)"))
    return choices


AUDIO_SOURCES = [("computer", "Computer audio (Zoom, Teams, browser…)"), ("mic", "Microphone")]
THEMES = [("dark", "Dark"), ("light", "Light")]

DEFAULT_MODEL = "assemblyai-stt-3-7-realtime-agent"
DEFAULT_MODE = "max_accuracy"
RECOMMENDED_MIN_KEY_TERMS = 90
MAX_TERM_LEN = live_sdk.MAX_KEY_TERM_LEN        # 50
MAX_KEY_TERMS = live_sdk.MAX_KEY_TERMS          # 100
PROMPT_END = ("Spell technical terms, acronyms, model names and product names "
              "exactly as engineers write them.")

TERM_BOXES = ("key_terms", "master_terms", "extra_terms")
BOX_TITLES = {
    "api_key": "AssemblyAI API key",
    "topic_prompt": "TOPIC_PROMPT",
    "key_terms": "KEY_TERMS",
    "master_terms": "MASTER_TERMS",
    "extra_terms": "EXTRA_HIGHLIGHT_TERMS",
}

# ---------------------------------------------------------------- parsing
_TRANSLATE = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u2032": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2033": '"',
    "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u2011": "-", "\u2010": "-",
    "\u00a0": " ", "\u2009": " ", "\u202f": " ", "\u200b": "", "\ufeff": "",
})
_BULLET = re.compile(r"^(?:[-*\u2022\u25cf\u25aa+>]|\d{1,3}[.)])\s+")
_QUOTED = re.compile(r'"([^"]*)"' r"|'([^']*)'")
_LEFTOVER_LIST = re.compile(r"^[\s,\[\]()]*(#.*)?$")


def _clean_term(t):
    t = t.strip()
    for _ in range(3):                       # e.g. "- **`LoRA`**,"
        before = t
        t = _BULLET.sub("", t).strip()
        t = t.replace("**", "").replace("__", "").replace("`", "").strip()
        t = t.rstrip(",;").strip()
        if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'":
            t = t[1:-1].strip()
        if t == before:
            break
    return re.sub(r"\s+", " ", t)


def _is_heading(line):
    s = line.strip()
    return (s.startswith("```") or s.startswith("#") and (s[1:2] in ("#", " ", ""))
            or s.endswith(":") or s.upper().startswith("COUNTS:"))


def parse_terms(text):
    """Pasted text -> list of terms (order kept, duplicates kept for validation).
    Accepts one term per line, comma-separated text, or Python-list lines such as
    '"LoRA", "vLLM",' copied from live_sdk.py. Strips bullets, numbering, quotes,
    markdown, smart quotes/dashes, code fences, headings and blank lines."""
    terms = []
    for raw in (text or "").translate(_TRANSLATE).splitlines():
        line = raw.strip()
        if not line or _is_heading(line):
            continue
        quoted = [a or b for a, b in _QUOTED.findall(line)]
        if quoted and _LEFTOVER_LIST.match(_QUOTED.sub("", line)):
            parts = quoted                    # python list line
        else:
            parts = line.split(",")
        for p in parts:
            t = _clean_term(p)
            if t and not _is_heading(t):
                terms.append(t)
    return terms


def parse_prompt(text):
    """Pasted topic prompt -> one clean paragraph."""
    lines = [l for l in (text or "").translate(_TRANSLATE).splitlines()
             if l.strip() and not l.strip().startswith("```")
             and not re.match(r"^\s*#{1,6}\s", l)]
    s = re.sub(r"\s+", " ", " ".join(lines)).strip()
    if len(s) >= 2 and s[0] == s[-1] == '"':
        s = s[1:-1].strip()
    return s


def terms_to_text(terms):
    return "\n".join(terms)


def unique(terms):
    """De-duplicate ignoring case, keep the first spelling and the order."""
    seen, out = set(), []
    for t in terms:
        k = t.lower()
        if k not in seen:
            seen.add(k)
            out.append(t)
    return out


# ---------------------------------------------------------------- validation
def validate(fields):
    """fields: dict with topic_prompt, key_terms, master_terms, extra_terms (raw text).
    Returns (errors, warnings, parsed); errors/warnings map box name -> [messages]."""
    errors = {k: [] for k in BOX_TITLES}
    warnings = {k: [] for k in BOX_TITLES}
    parsed = {"topic_prompt": parse_prompt(fields.get("topic_prompt", ""))}
    for box in TERM_BOXES:
        parsed[box] = parse_terms(fields.get(box, ""))

    prompt = parsed["topic_prompt"]
    if not prompt:
        errors["topic_prompt"].append("Paste the topic prompt (one paragraph).")
    else:
        words = len(prompt.split())
        if words > 250:
            warnings["topic_prompt"].append(f"{words} words - a shorter prompt (60-120) works best.")
        if not prompt.rstrip().endswith(PROMPT_END):
            warnings["topic_prompt"].append(
                'Tip: end it with "Spell technical terms, acronyms, model names and '
                'product names exactly as engineers write them."')

    kt = parsed["key_terms"]
    if not kt:
        errors["key_terms"].append("Paste at least one key term (one per line).")
    else:
        errors["key_terms"] += live_sdk.check_key_terms(kt)
        if len(kt) < RECOMMENDED_MIN_KEY_TERMS:
            warnings["key_terms"].append(
                f"{len(kt)} terms - {RECOMMENDED_MIN_KEY_TERMS}-{MAX_KEY_TERMS} gives the best accuracy.")

    for box in ("master_terms", "extra_terms"):
        for i, t in enumerate(parsed[box], 1):
            if len(t) > MAX_TERM_LEN:
                errors[box].append(f"term {i} is too long ({len(t)} > {MAX_TERM_LEN} chars): {t[:60]!r}")
        parsed[box] = unique(parsed[box])
    return errors, warnings, parsed


def has_errors(errors):
    return any(errors.values())


# ---------------------------------------------------------------- settings
_COPIED = ("SAMPLE_RATE", "SHOW_LIVE_WORD", "PAUSE_GAP_SECONDS", "PAUSE_LINE_BREAKS",
           "BOLD_KNOWN_TERMS", "BOLD_SPACY", "BOLD_STYLE", "HIGHLIGHT_COLOR",
           "_get", "split_words", "new_locked_words", "computer_audio_stream",
           "microphone_stream")


def build_settings(parsed, options, api_key):
    """The object CaptionBox reads, with the same attribute names as live_sdk.py."""
    s = types.SimpleNamespace(**{name: getattr(live_sdk, name) for name in _COPIED})
    s.API_KEY = api_key
    s.TOPIC_PROMPT = parsed["topic_prompt"]
    s.KEY_TERMS = list(parsed["key_terms"])
    s.MASTER_TERMS = list(parsed["master_terms"])
    s.EXTRA_HIGHLIGHT_TERMS = list(parsed["extra_terms"])
    s.HIGHLIGHT_TERMS = unique(s.KEY_TERMS + s.MASTER_TERMS + s.EXTRA_HIGHLIGHT_TERMS)
    s.SPEECH_MODEL = options.get("model") or DEFAULT_MODEL
    s.MODE = options.get("mode") or DEFAULT_MODE
    s.AUDIO_SOURCE = options.get("audio") or "computer"
    s.THEME = options.get("theme") or "dark"
    s.READ_ALONG = str(options.get("read_along", "0")) == "1"
    s.MIC_DEVICE = options.get("mic") or ""
    return s


# ---------------------------------------------------------------- profiles
def data_dir():
    base = os.environ.get("LOCKLINE_DATA_DIR") or os.path.join(
        os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
    os.makedirs(os.path.join(base, "profiles"), exist_ok=True)
    return base


def _profile_path(name):
    safe = re.sub(r"[^\w\- ]", "_", name).strip()[:60] or "profile"
    return os.path.join(data_dir(), "profiles", safe + ".json")


PROFILE_KEYS = ("topic_prompt", "key_terms", "master_terms", "extra_terms",
                "model", "mode", "audio", "theme", "read_along",   # read_along: "1" / "0"
                "mic")                                             # mic: device name, "" = default


def resource_path(name):
    """File next to this script, or inside the PyInstaller bundle."""
    import sys
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


SAMPLE_FILE = "sample_profile.json"


def default_profile():
    """First-run boxes: the neutral sample (sample_profile.json) shipped with the app,
    so it works right away. Falls back to live_sdk.py's lists if the file is missing."""
    try:
        with open(resource_path(SAMPLE_FILE), encoding="utf-8") as fh:
            data = json.load(fh)
        out = {k: data[k] for k in PROFILE_KEYS if isinstance(data.get(k), str)}
        if len(out) == len(PROFILE_KEYS):
            return out
    except (OSError, ValueError):
        pass
    return live_sdk_profile()


def live_sdk_profile():
    """The lists in live_sdk.py (what live_box.py uses from the terminal)."""
    return {
        "topic_prompt": live_sdk.TOPIC_PROMPT,
        "key_terms": terms_to_text(live_sdk.KEY_TERMS),
        "master_terms": terms_to_text(live_sdk.MASTER_TERMS),
        "extra_terms": terms_to_text(live_sdk.EXTRA_HIGHLIGHT_TERMS),
        "model": live_sdk.SPEECH_MODEL if live_sdk.SPEECH_MODEL in dict(MODELS) else DEFAULT_MODEL,
        "mode": live_sdk.MODE if live_sdk.MODE in dict(MODES) else DEFAULT_MODE,
        "audio": live_sdk.AUDIO_SOURCE if live_sdk.AUDIO_SOURCE in dict(AUDIO_SOURCES) else "computer",
        "theme": getattr(live_sdk, "THEME", "dark"),
        "read_along": "1" if getattr(live_sdk, "READ_ALONG", False) else "0",
        "mic": getattr(live_sdk, "MIC_DEVICE", ""),
    }


def list_profiles():
    folder = os.path.join(data_dir(), "profiles")
    names = []
    for f in sorted(os.listdir(folder), key=str.lower):
        if f.endswith(".json"):
            try:
                with open(os.path.join(folder, f), encoding="utf-8") as fh:
                    names.append(json.load(fh).get("name") or f[:-5])
            except (OSError, ValueError):
                pass
    return names


def save_profile(name, fields):
    data = {k: fields.get(k, "") for k in PROFILE_KEYS}   # never the API key
    data["name"] = name
    path = _profile_path(name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    set_last_profile(name)
    return path


def load_profile(name):
    try:
        with open(_profile_path(name), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    base = default_profile()
    base.update({k: data[k] for k in PROFILE_KEYS if isinstance(data.get(k), str)})
    return base


def delete_profile(name):
    try:
        os.remove(_profile_path(name))
    except OSError:
        pass


def _last_path():
    return os.path.join(data_dir(), "last.json")


def get_last_profile():
    try:
        with open(_last_path(), encoding="utf-8") as fh:
            return json.load(fh).get("profile")
    except (OSError, ValueError):
        return None


def set_last_profile(name):
    try:
        with open(_last_path(), "w", encoding="utf-8") as fh:
            json.dump({"profile": name}, fh)
    except OSError:
        pass


# ---------------------------------------------------------------- API key
_session_key = [None]           # used only if Credential Manager is unavailable


def _keyring():
    if os.environ.get("LOCKLINE_NO_KEYRING"):
        return None
    try:
        import keyring
        return keyring
    except Exception:
        return None


def get_api_key():
    """Saved key (Credential Manager), else this session's key, else .env / environment."""
    kr = _keyring()
    if kr:
        try:
            k = kr.get_password(KEYRING_SERVICE, KEYRING_USER)
            if k:
                return k
        except Exception:
            pass
    return _session_key[0] or live_sdk.API_KEY or ""


def save_api_key(key):
    """Returns True if stored in Windows Credential Manager, False if kept for this
    session only. The key is never written to any file by this app."""
    _session_key[0] = key
    kr = _keyring()
    if kr:
        try:
            kr.set_password(KEYRING_SERVICE, KEYRING_USER, key)
            return True
        except Exception:
            pass
    return False


def check_api_key(key, model=DEFAULT_MODEL, mode=DEFAULT_MODE, timeout=12.0):
    """Open one AssemblyAI streaming session (no audio) and close it.
    Returns (ok, message). Never includes the key in the message."""
    from assemblyai.streaming.v3 import (RealTimeEvents, RealTimeParameters,
                                         RealTimeTranscriber, RealTimeTranscriberOptions)
    if not key or not key.strip():
        return False, "Enter your AssemblyAI API key first."
    done = threading.Event()
    result = {}

    def on_begin(_c, _e):
        result["ok"] = True
        done.set()

    def on_error(_c, e):
        result.setdefault("err", str(e))
        done.set()

    client = RealTimeTranscriber(RealTimeTranscriberOptions(
        api_key=key.strip(), api_host="streaming.assemblyai.com"))
    client.on(RealTimeEvents.Begin, on_begin)
    client.on(RealTimeEvents.Error, on_error)
    try:
        client.connect(RealTimeParameters(sample_rate=live_sdk.SAMPLE_RATE,
                                          speech_model=model, mode=mode))
        done.wait(timeout)
    except Exception as ex:
        result.setdefault("err", str(ex))
    finally:
        try:
            client.disconnect(terminate=False)
        except Exception:
            pass
    if result.get("ok"):
        return True, "Key works"
    msg = (result.get("err") or "No answer from AssemblyAI (check your internet).").replace(key.strip(), "***")
    if "401" in msg or "403" in msg or "nauthori" in msg:
        msg = "Key was rejected by AssemblyAI. " + msg
    return False, msg[:160]
