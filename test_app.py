"""
Offline tests for the Lockline Live app: paste parser, validation, settings,
profiles / key storage, setup window, CaptionBox with app settings, ⚙ -> setup,
and the app loop. No audio, no AssemblyAI, no network, no real Credential Manager.

    .venv\\Scripts\\python.exe test_app.py
"""

import glob
import os
import socket
import sys
import tempfile
import time

TMP = tempfile.mkdtemp(prefix="lockline_test_")
os.environ["LOCKLINE_DATA_DIR"] = TMP            # profiles go to a temp folder
os.environ["LOCKLINE_NO_KEYRING"] = "1"          # never touch the real Credential Manager


def _no_network(*a, **k):
    raise AssertionError("test tried to open a network connection")


socket.create_connection = _no_network
socket.socket.connect = _no_network

import live_sdk                                  # noqa: E402
import live_box                                  # noqa: E402
import profiles as pf                            # noqa: E402
import setup_window                              # noqa: E402

live_sdk.PAUSE_GAP_SECONDS = 9999
live_box.CaptionBox.start = lambda self: None    # never connect to AssemblyAI

FAKE_KEY = "fake_key_SECRET_9f8e7d6c5b4a"
failures = []

CHATGPT_KEY_TERMS = """LLM
RAG
agentic AI
LangGraph
LangChain
LlamaIndex
MCP
vLLM
AWS
EKS
SageMaker
PySpark
Databricks
OpenSearch
PyTorch
TensorFlow
Hugging Face
Transformers
LoRA
QLoRA
PEFT
RLHF
DPO
SFT
GPT-4o
GPT-5
Claude
Llama 3
Mistral
Gemini
BERT
embeddings
vector database
Pinecone
FAISS
HNSW
BM25
hybrid search
reranker
chunking
prompt engineering
few-shot
chain-of-thought
ReAct
multi-agent
tool calling
function calling
guardrails
hallucination
RAGAS
LLM-as-a-judge
MLOps
MLflow
Kubeflow
Docker
Kubernetes
CI/CD
Airflow
Bedrock
Lambda
S3
FastAPI
Python
CUDA
GPU
quantization
GGUF
AWQ
KV cache
PagedAttention
TensorRT-LLM
Triton
ONNX
tokenizer
context window
self-attention
fine-tuning
transformer
CNN
RNN
LSTM
XGBoost
scikit-learn
precision
recall
F1 score
AUC
NLP
NER
OpenAI
Anthropic
Unity Catalog
Delta Lake
Spark
distillation
inference
latency"""


def check(cond, msg):
    print(("  PASS  " if cond else "  FAIL  ") + msg)
    if not cond:
        failures.append(msg)


def pump_until(root, cond, timeout=5.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            root.update()
        except Exception:
            break
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def exists(root):
    try:
        return bool(root.winfo_exists())
    except Exception:
        return False


def good_fields(**over):
    f = pf.default_profile()
    f.update(over)
    return f


def test_parser():
    print("\n--- paste parser ---")
    messy = ("### KEY_TERMS\n```text\n- **LoRA**\n1. vLLM\n2) \u201cGPT-4o\u201d,\n\n"
             "\u2022 Llama\u20133.1\u20138B\nCloud:\nC#\nk-NN\n`FAISS`\n```\n"
             "COUNTS: KEY_TERMS=3, MASTER_TERMS=4")
    check(pf.parse_terms(messy) == ["LoRA", "vLLM", "GPT-4o", "Llama-3.1-8B", "C#", "k-NN", "FAISS"],
          "bullets, numbers, **, backticks, smart quotes/dashes, fences, headings, COUNTS removed")
    pyl = '    # Agentic AI\n    "LangGraph", "LangChain", "Model Context Protocol",\n    "recall@10", "CI/CD",'
    check(pf.parse_terms(pyl) == ["LangGraph", "LangChain", "Model Context Protocol", "recall@10", "CI/CD"],
          "Python-list lines copied from live_sdk.py")
    check(pf.parse_terms("RAG, BM25 ,HNSW,  Bandhan Bank") == ["RAG", "BM25", "HNSW", "Bandhan Bank"],
          "comma-separated line")
    check(pf.parse_terms("Hugging Face's hub\n  \n\t\nNeMo   Guardrails ") == ["Hugging Face's hub", "NeMo Guardrails"],
          "apostrophes kept, blank lines dropped, spaces collapsed")
    check(pf.parse_terms("") == [] and pf.parse_terms(None) == [], "empty paste -> no terms")
    check(pf.parse_prompt('### TOPIC_PROMPT\n```text\nHello   world\nsecond line.\n```') == "Hello world second line.",
          "topic prompt: fences/heading removed, joined into one paragraph")
    check(pf.parse_terms(CHATGPT_KEY_TERMS) == CHATGPT_KEY_TERMS.splitlines(), "ChatGPT sample parsed unchanged")
    check(len(pf.parse_terms(CHATGPT_KEY_TERMS)) == 97, "ChatGPT sample has 97 terms")


def test_validation():
    print("\n--- validation ---")
    e, w, p = pf.validate(good_fields())
    check(not pf.has_errors(e) and not w["key_terms"], "first-run sample profile is valid (no errors/warnings)")
    check(90 <= len(p["key_terms"]) <= 100 and len(p["master_terms"]) >= 200 and len(p["extra_terms"]) >= 100,
          f"sample has {len(p['key_terms'])} / {len(p['master_terms'])} / {len(p['extra_terms'])} terms")
    raw = " ".join(pf.default_profile().values()).lower()
    check(not any(w_ in raw for w_ in ("cotiviti", "bandhan", "fiddler", "bioclinicalbert")),
          "sample contains none of the personal interview lists")
    check(pf.default_profile()["topic_prompt"] != live_sdk.TOPIC_PROMPT, "sample differs from live_sdk.py lists")
    check(not set(map(str.lower, p["extra_terms"])) & set(map(str.lower, p["master_terms"])),
          "sample: extra terms don't repeat master terms")
    e, _, p = pf.validate(pf.live_sdk_profile())
    check(not pf.has_errors(e) and len(p["key_terms"]) == 100 and len(p["master_terms"]) == 206,
          "live_sdk.py lists still valid (100 / 206 terms)")
    e, w, p = pf.validate(good_fields(key_terms=CHATGPT_KEY_TERMS))
    check(not e["key_terms"] and not w["key_terms"], "ChatGPT 97-term paste: no errors, no warnings")
    e, _, _ = pf.validate(good_fields(key_terms="\n".join(f"term{i}" for i in range(101))))
    check(any("101 terms" in m for m in e["key_terms"]), "101 key terms -> error")
    e, _, _ = pf.validate(good_fields(key_terms="LoRA\n" + "x" * 51))
    check(any("too long" in m for m in e["key_terms"]), "51-char key term -> error")
    e, _, _ = pf.validate(good_fields(key_terms="LoRA\nvLLM\nlora"))
    check(any("duplicate" in m for m in e["key_terms"]), "duplicate key term (any case) -> error")
    e, w, _ = pf.validate(good_fields(key_terms="\n".join(f"term{i}" for i in range(89))))
    check(not e["key_terms"] and any("89 terms" in m for m in w["key_terms"]), "89 key terms -> warning only")
    e, _, _ = pf.validate(good_fields(key_terms=""))
    check(bool(e["key_terms"]), "empty KEY_TERMS -> error")
    e, _, _ = pf.validate(good_fields(topic_prompt="   "))
    check(bool(e["topic_prompt"]), "empty TOPIC_PROMPT -> error")
    e, w, _ = pf.validate(good_fields(topic_prompt="Interview about RAG."))
    check(not e["topic_prompt"] and w["topic_prompt"], "prompt without the spelling sentence -> tip only")
    e, _, p = pf.validate(good_fields(master_terms="Kafka\nkafka\nDBT\ndbt\nSnowflake"))
    check(not e["master_terms"] and p["master_terms"] == ["Kafka", "DBT", "Snowflake"],
          "bold-only duplicates removed silently")
    e, _, _ = pf.validate(good_fields(extra_terms="ok\n" + "y" * 51))
    check(any("term 2" in m for m in e["extra_terms"]), "bold-only term > 50 chars -> error naming the line")


def test_settings():
    print("\n--- settings for the caption box ---")
    f = good_fields(key_terms="LoRA\nvLLM", master_terms="LoRA\nKafka", extra_terms="kafka\nZorblax",
                    model="assemblyai-stt-3-7-realtime", mode="balanced", audio="mic", theme="light")
    _, _, p = pf.validate(f)
    s = pf.build_settings(p, f, FAKE_KEY)
    check(s.API_KEY == FAKE_KEY and s.KEY_TERMS == ["LoRA", "vLLM"], "key and KEY_TERMS passed through")
    check(s.HIGHLIGHT_TERMS == ["LoRA", "vLLM", "Kafka", "Zorblax"], "HIGHLIGHT_TERMS = key + master + extra, de-duplicated")
    check((s.SPEECH_MODEL, s.MODE, s.AUDIO_SOURCE, s.THEME) ==
          ("assemblyai-stt-3-7-realtime", "balanced", "mic", "light"), "model / mode / audio / theme from dropdowns")
    check(s.SAMPLE_RATE == 16000 and s.split_words is live_sdk.split_words
          and s.computer_audio_stream is live_sdk.computer_audio_stream, "audio + helpers come from live_sdk")
    check(pf.MODELS[0][0] == "assemblyai-stt-3-7-realtime-agent" and "recommended" in pf.MODELS[0][1]
          and pf.DEFAULT_MODEL == pf.MODELS[0][0], "realtime-agent is first, default and marked (recommended)")
    check([m for m, _ in pf.MODES] == ["max_accuracy", "balanced", "min_latency"], "mode choices")


def test_profiles_and_key():
    print("\n--- profiles and API key ---")
    f = good_fields(key_terms="LoRA\nvLLM", mode="min_latency")
    pf.save_profile("Cotiviti interview", f)
    check("Cotiviti interview" in pf.list_profiles(), "profile saved and listed")
    g = pf.load_profile("Cotiviti interview")
    check(g["key_terms"] == "LoRA\nvLLM" and g["mode"] == "min_latency", "profile loads back the same")
    check(pf.get_last_profile() == "Cotiviti interview", "last profile remembered")
    pf.save_profile("weird/name:*?", f)
    check("weird/name:*?" in pf.list_profiles(), "odd characters in a profile name are safe")
    pf.delete_profile("weird/name:*?")
    check("weird/name:*?" not in pf.list_profiles(), "profile deleted")
    stored = pf.save_api_key(FAKE_KEY)
    check(stored is False and pf.get_api_key() == FAKE_KEY, "without Credential Manager the key is kept for the session")
    leaked = [p for p in glob.glob(os.path.join(TMP, "**", "*"), recursive=True)
              if os.path.isfile(p) and FAKE_KEY in open(p, encoding="utf-8", errors="ignore").read()]
    check(not leaked, "API key is not written to any profile / settings file")
    ok, msg = pf.check_api_key("")
    check(not ok and "Enter" in msg, "Test with empty key -> asks for the key (no network)")
    ok, msg = pf.check_api_key(FAKE_KEY, timeout=2)
    check(not ok and FAKE_KEY not in msg, "Test with network blocked -> fails, message never shows the key")
    live_sdk.API_KEY, saved = None, live_sdk.API_KEY
    try:
        live_sdk.require_api_key()
        check(False, "terminal start-up still stops without a key")
    except SystemExit as ex:
        check(".env" in str(ex), "terminal start-up still stops without a key")
    live_sdk.API_KEY = saved


def test_setup_window():
    print("\n--- setup window ---")
    for n in pf.list_profiles():
        pf.delete_profile(n)
    win = setup_window.SetupWindow()
    root = win.root
    root.update()
    check(win.current == setup_window.DEFAULT_NAME, "first run creates the Default profile")
    n_sample = len(pf.parse_terms(pf.default_profile()["key_terms"]))
    check(len(pf.parse_terms(win.boxes["key_terms"].get("1.0", "end"))) == n_sample
          and "software engineer" in win.boxes["topic_prompt"].get("1.0", "end"),
          "first run pre-fills the neutral sample")
    check("recommended" in win.model_var.get() and "max_accuracy" in win.mode_var.get(),
          "model defaults to realtime-agent (recommended), mode to max_accuracy")
    check(win.key_var.get() == FAKE_KEY, "key field pre-filled with the saved key")
    check(win.key_entry.cget("show") == "•", "key is masked")
    win.update_counters()
    check(win.counters["key_terms"].cget("text") == f"{n_sample}/100", f"KEY_TERMS counter shows {n_sample}/100")
    check("Bold words in total" in win.total_lbl.cget("text"),
          "total bold words counter shown")
    check(bool(setup_window.read_chatgpt_prompt()), "ChatGPT prompt file is found for the Copy button")
    win.copy_prompt()
    check(root.clipboard_get().startswith("# Lockline Live"), "Copy ChatGPT prompt puts it on the clipboard")

    kt = win.boxes["key_terms"]
    kt.delete("1.0", "end")
    kt.insert("1.0", "\n".join(f"term{i}" for i in range(101)))
    win.key_var.set("")
    win.start()
    root.update()
    check(win.result is None and exists(root), "Start with bad input does not start")
    check("101 terms" in win.notes["key_terms"].cget("text"), "error shown under KEY_TERMS")
    check("Enter your AssemblyAI API key" in win.key_msg.cget("text"), "missing key error shown")
    win.update_counters()
    check(win.counters["key_terms"].cget("text") == "101/100", "counter shows 101/100")

    kt.delete("1.0", "end")
    kt.insert("1.0", CHATGPT_KEY_TERMS)
    win.mode_var.set(dict(pf.MODES)["balanced"])
    win.model_var.set(dict(pf.MODELS)["assemblyai-stt-3-7-realtime"])
    win.key_var.set(FAKE_KEY)
    win.start()
    pump_until(root, lambda: not exists(root))
    s = win.result
    check(s is not None and not exists(root), "Start with good input closes setup and returns settings")
    check(s is not None and len(s.KEY_TERMS) == 97 and s.MODE == "balanced"
          and s.SPEECH_MODEL == "assemblyai-stt-3-7-realtime", "settings carry the pasted terms and dropdown choices")
    check(pf.load_profile(setup_window.DEFAULT_NAME)["mode"] == "balanced", "Start saves the profile")
    return s


def test_caption_box(settings):
    print("\n--- caption box with app settings ---")
    settings.MASTER_TERMS = settings.MASTER_TERMS + ["Zorblax Engine"]
    settings.HIGHLIGHT_TERMS = pf.unique(settings.HIGHLIGHT_TERMS + ["Zorblax Engine"])
    settings.THEME = "light"
    settings.BOLD_SPACY = False
    flag = {"setup": False}
    box = live_box.CaptionBox(settings, on_setup=lambda: flag.update(setup=True))
    check(box.cfg is settings, "box reads the app settings, not live_sdk")
    check(box.theme == "light", "theme from the setup screen")
    check(any(b.cget("text") == "⚙" for b in box.buttons), "⚙ button shown")
    words = "we deployed the Zorblax Engine with vLLM today".split()
    box.on_turn({"turn_order": 0, "end_of_turn": True,
                 "words": [{"text": w, "word_is_final": True} for w in words]})
    for _ in range(3):
        box.pump()
        box.root.update()
    t = box.text
    txt = t.get("1.0", "end")
    r = t.tag_ranges("bold")
    bolded = " ".join(t.get(a, b) for a, b in zip(r[0::2], r[1::2]))
    check("Zorblax Engine" in txt and "Zorblax Engine" in bolded, "a term only in the pasted list is bolded")
    check("vLLM" in bolded and "deployed" not in bolded, "key term bolded, plain words not")
    root = box.root
    box.open_setup()
    pump_until(root, lambda: not exists(root))
    check(not exists(root) and flag["setup"], "⚙ closes the box and asks for the setup screen")

    box2 = live_box.CaptionBox(settings)
    check(not any(b.cget("text") == "⚙" for b in box2.buttons), "no ⚙ when run without the app (live_box.py)")
    root2 = box2.root
    box2.close()
    pump_until(root2, lambda: not exists(root2))


def test_app_loop(settings):
    print("\n--- app loop: setup -> box -> ⚙ -> setup -> close ---")
    import app
    calls = {"setup": 0, "box": 0}
    results = [settings, None]

    class FakeSetup:
        def run(self):
            calls["setup"] += 1
            return results.pop(0)

    real_box = live_box.CaptionBox

    def fake_box(s, on_setup=None):
        calls["box"] += 1
        b = real_box(s, on_setup=on_setup)
        b.root.after(200, b.open_setup)
        return b

    setup_window.SetupWindow, saved_sw = FakeSetup, setup_window.SetupWindow
    live_box.CaptionBox = fake_box
    try:
        app.main()
    finally:
        live_box.CaptionBox = real_box
        setup_window.SetupWindow = saved_sw
    check(calls == {"setup": 2, "box": 1}, f"setup shown twice, box once ({calls})")


def main():
    print("=== Lockline Live app tests (offline) ===")
    test_parser()
    test_validation()
    test_settings()
    test_profiles_and_key()
    s = test_setup_window()
    if s is not None:
        s.BOLD_SPACY = False
        test_caption_box(s)
        test_app_loop(s)
    print()
    if failures:
        print(f"{len(failures)} FAILED:")
        for f in failures:
            print("  - " + f)
        sys.exit(1)
    print("ALL PASSED")


if __name__ == "__main__":
    main()
