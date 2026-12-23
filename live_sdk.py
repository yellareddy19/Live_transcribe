"""
Live transcription with AssemblyAI (official SDK) + topic words + instant display.

Setup (one time, in the VS Code terminal):
    pip install -U assemblyai PyAudioWPatch numpy spacy
    python -m spacy download en_core_web_sm     (optional: smart bolding in live_box.py)

API key: put it in the .env file in this folder (loaded automatically):
    ASSEMBLYAI_API_KEY=your_key

Run:
    python live_sdk.py               (Mac: python3 live_sdk.py)

Display:
    white text = locked in, will never change
    grey text  = the word being spoken right now (may change for a moment)
Stop with Ctrl+C.
"""

import logging
import os
import queue
import sys
import time
import threading

import numpy as np
import pyaudiowpatch as pyaudio   # pip install PyAudioWPatch  (Windows)
from assemblyai.streaming.v3 import (
    BeginEvent,
    RealTimeError,
    RealTimeEvents,
    RealTimeParameters,
    RealTimeTranscriber,
    RealTimeTranscriberOptions,
    TerminationEvent,
    TurnEvent,
)

# ---------------------------------------------------------------
# EDIT BEFORE EACH MEETING
# ---------------------------------------------------------------
TOPIC_PROMPT = (
    "Technical interview for a Senior AI/ML Engineer covering agentic AI with "
    "LangGraph and MCP, RAG over large catalogs with hybrid search, LLM "
    "fine-tuning with LoRA and DPO, serving with vLLM on AWS EKS, RAG evaluation "
    "and guardrails, MLOps, PySpark and Databricks pipelines, fraud and healthcare "
    "ML, Docker, Kubernetes, CI/CD, and teamwork. Spell technical terms, acronyms, "
    "model names and product names exactly as engineers write them."
)

# Sent to AssemblyAI. Max 100 terms, each up to 50 characters, no duplicates
# (checked at startup). Chosen for words a speech engine is likely to mishear.
KEY_TERMS = [
    # Agentic AI
    "LangGraph", "LangChain", "LlamaIndex", "LangSmith", "Model Context Protocol",
    "MCP", "MCP server", "A2A protocol", "LLM-as-a-judge", "Postgres checkpointer",
    "human-in-the-loop", "ReAct", "CrewAI", "AutoGen",
    # RAG and search
    "RAG", "BM25", "HNSW", "k-NN", "RRF", "reciprocal rank fusion", "recall@10",
    "OpenSearch", "FAISS", "Pinecone", "pgvector", "reranking",
    # LLMs and fine-tuning
    "LLM", "LoRA", "QLoRA", "PEFT", "DPO", "TRL", "RLHF", "SFT", "Llama-3.1-8B",
    "Mistral-7B", "GPT-4o", "Claude", "BioClinicalBERT", "LayoutLMv3",
    "Hugging Face", "vLLM", "FP8 quantization", "prefix caching", "KV cache",
    "NVIDIA NeMo", "NeMo Guardrails", "PII redaction", "chain-of-thought",
    # Evaluation and monitoring
    "RAGAS", "ROUGE", "BLEU", "Evidently AI", "Arize AI", "Fiddler AI",
    "Prometheus", "Grafana", "p99 latency", "NIST AI RMF",
    # Cloud and MLOps
    "SageMaker", "Bedrock", "EKS", "CodePipeline", "Textract", "KMS", "JWT",
    "Vertex AI", "BigQuery", "Kubernetes", "kubectl", "Helm", "HPA", "KEDA",
    "Terraform", "CI/CD", "GitHub Actions", "MLflow", "Airflow", "MLOps",
    # Data engineering
    "PySpark", "Databricks", "Delta Lake", "HiveQL", "HDFS", "Snowflake",
    "DynamoDB", "Kafka",
    # Machine learning
    "PyTorch", "scikit-learn", "XGBoost", "LightGBM", "LSTM", "SHAP",
    "TreeExplainer", "Optuna",
    # APIs, domain and companies
    "FastAPI", "Pydantic", "ICD-10", "Cotiviti", "Bandhan Bank",
]

# Used ONLY for bolding in the caption box. Never sent to AssemblyAI. No limit.
MASTER_TERMS = [
    # Agentic AI
    "LangGraph", "LangChain", "LlamaIndex", "LangSmith", "multi-agent orchestration",
    "multi-agent RAG", "Model Context Protocol", "MCP", "MCP server", "MCP client",
    "A2A protocol", "Google A2A", "agent card", "tool calling", "function calling",
    "LLM-as-a-judge", "Query Planner", "conditional routing", "Postgres checkpointer",
    "human-in-the-loop", "ReAct", "CrewAI", "AutoGen",
    # RAG and search
    "RAG", "retrieval-augmented generation", "hybrid search", "BM25", "HNSW", "k-NN",
    "RRF", "reciprocal rank fusion", "recall@10", "OpenSearch", "Amazon OpenSearch",
    "FAISS", "Pinecone", "Chroma", "pgvector", "embeddings", "vector database",
    "chunking", "reranking", "semantic search", "cosine similarity", "context window",
    "hallucination",
    # LLMs and fine-tuning
    "LLM", "LoRA", "QLoRA", "PEFT", "DPO", "TRL", "RLHF", "SFT", "Llama-3.1-8B",
    "Llama 3.1", "Mistral-7B", "GPT-4", "GPT-4o", "Claude", "BioClinicalBERT",
    "LayoutLMv3", "Hugging Face", "HuggingFace", "transformer", "vLLM",
    "FP8 quantization", "quantization", "continuous batching", "prefix caching",
    "KV cache", "NVIDIA NeMo", "NeMo Guardrails", "guardrails", "prompt injection",
    "PII redaction", "prompt engineering", "chain-of-thought", "few-shot", "tokens",
    "inference",
    # Evaluation and monitoring
    "RAGAS", "faithfulness", "answer relevancy", "context recall", "context precision",
    "ROUGE", "BLEU", "Evidently AI", "Arize AI", "Fiddler AI", "AWS Model Monitor",
    "model drift", "data drift", "Prometheus", "Grafana", "p95 latency", "p99 latency",
    "observability", "NIST AI RMF",
    # Cloud and MLOps
    "AWS", "SageMaker", "Bedrock", "EKS", "Lambda", "CodePipeline", "Aurora", "KMS",
    "JWT", "Textract", "Azure ML", "Azure Data Lake Gen2", "Azure Event Hubs", "GCP",
    "Vertex AI", "BigQuery", "Cloud Dataflow", "Google Cloud Storage", "Docker",
    "Dockerfile", "Kubernetes", "kubectl", "Helm", "HPA", "KEDA", "autoscaling",
    "Terraform", "Jenkins", "CI/CD", "GitHub Actions", "MLflow", "Airflow", "MLOps",
    "model deployment", "microservices",
    # Data engineering
    "Python", "SQL", "PySpark", "Spark", "Scala", "Spark SQL", "HiveQL", "Hive",
    "HDFS", "Hadoop", "Databricks", "Delta Lake", "Snowflake", "DynamoDB", "Oracle",
    "Kafka", "Apache Kafka", "Spark Streaming", "Structured Streaming", "watermarking",
    "micro-batch", "feature store", "point-in-time correct", "ETL", "data pipeline",
    "partitioning", "bucketing", "predicate pushdown",
    # Machine learning
    "PyTorch", "TensorFlow", "scikit-learn", "XGBoost", "LightGBM", "Isolation Forest",
    "autoencoder", "LSTM", "SHAP", "TreeExplainer", "LIME", "Optuna",
    "Bayesian optimization", "stratified k-fold", "Prophet", "ARIMA",
    "demand forecasting", "fraud detection", "AML", "anomaly detection",
    # APIs and tools
    "FastAPI", "Pydantic", "REST API", "async", "Git", "GitHub", "GitLab",
    "GitHub Copilot", "Cursor", "Claude Code", "Tableau", "Power BI", "PyTest",
    # Domain and companies
    "ICD-10", "CMS", "EOB", "claims", "fraud waste and abuse", "PayPal", "Cotiviti",
    "Bandhan Bank", "Tesco", "conversational commerce",
]

# Extra words worth bolding that are not in the master list.
EXTRA_HIGHLIGHT_TERMS = [
    "Llama", "Llama 3", "Mistral", "GPT", "OpenAI", "Azure OpenAI", "Anthropic",
    "Gemini", "BERT", "RoBERTa", "Ollama", "Weaviate", "Milvus", "Qdrant", "Cohere",
    "cross-encoder", "bi-encoder", "vector store", "embedding", "agentic", "AI agents",
    "multi-agent", "fine-tuning", "LLMOps", "GenAI", "generative AI", "NLP", "NER",
    "OCR", "GPU", "CUDA", "A100", "H100", "TensorRT", "Triton", "ONNX", "7B", "8B",
    "70B", "Azure", "AKS", "ECR", "EC2", "S3", "IAM", "CloudWatch", "API Gateway",
    "Step Functions", "Redshift", "Athena", "EMR", "Kinesis", "SQS", "SNS", "AWS Glue",
    "Kubeflow", "Argo CD", "Istio", "Docker Compose", "pandas", "NumPy", "Jupyter",
    "PostgreSQL", "Postgres", "Redis", "MongoDB", "Elasticsearch", "Unity Catalog",
    "Delta Live Tables", "MLlib", "dbt", "Agile", "Scrum", "Jira", "Confluence",
    "HIPAA", "PHI", "GDPR", "HL7", "FHIR", "NDCG", "MRR", "F1 score", "AUC",
    "A/B testing", "canary deployment", "blue-green deployment", "OAuth", "RBAC",
    "LangGraph Studio", "Streamlit", "Gradio", "SageMaker Pipelines",
]

HIGHLIGHT_TERMS = MASTER_TERMS + EXTRA_HIGHLIGHT_TERMS

# Bold important words in the caption box (styling only, all done locally)
BOLD_KNOWN_TERMS = True     # bold words from HIGHLIGHT_TERMS as soon as they appear
BOLD_SPACY = True           # after each sentence, spaCy finds other important words
# "blue"  = bold keywords in light blue (background stays the same)
# "plain" = just bold, same colour as the other text
BOLD_STYLE = "blue"
HIGHLIGHT_COLOR = None      # optional text colour for bold words, e.g. "#FFD54F"
                            # (when set, it is used instead of BOLD_STYLE)

# Caption box: when nobody speaks for PAUSE_GAP_SECONDS, the next words start
# PAUSE_LINE_BREAKS line breaks below the last text (2 = one empty line between),
# so a new speaker is easy to spot. 0 turns it off.
PAUSE_GAP_SECONDS = 8
PAUSE_LINE_BREAKS = 2

# Caption box colours: "dark" (white text on dark grey)
#                   or "light" (black text on see-through white). 🎨 switches.
THEME = "dark"

# "assemblyai-stt-3-7-realtime"       = built for meetings / live captions (cheaper)
# "assemblyai-stt-3-7-realtime-agent" = built for voice bots
SPEECH_MODEL = "assemblyai-stt-3-7-realtime-agent"

# "min_latency" (fastest) | "balanced" | "max_accuracy"
MODE = "max_accuracy"

# True = show the word being spoken in grey right away
# False = only show locked words (nothing on screen ever changes)
SHOW_LIVE_WORD = True

# "computer" = what plays through your speakers/headphones (Zoom, YouTube...)
# "mic"      = your microphone
AUDIO_SOURCE = "computer"

# Read-along: True = a second AssemblyAI session listens to YOUR microphone and a
# yellow highlight follows the word you are reading aloud (you can be muted in Zoom).
READ_ALONG = False

# Microphone for "mic" audio and read-along: "" = Windows default microphone, or
# (part of) a device name, e.g. "Microphone Array" for a laptop's built-in mic.
MIC_DEVICE = ""
# ---------------------------------------------------------------

MAX_KEY_TERMS, MAX_KEY_TERM_LEN = 100, 50


def check_key_terms(terms):
    """Return a list of problems with KEY_TERMS (empty list = valid for AssemblyAI)."""
    problems = []
    if len(terms) > MAX_KEY_TERMS:
        problems.append(f"{len(terms)} terms (max {MAX_KEY_TERMS})")
    seen = {}
    for t in terms:
        if not isinstance(t, str) or not t.strip():
            problems.append(f"empty or non-text term: {t!r}")
            continue
        if len(t) > MAX_KEY_TERM_LEN:
            problems.append(f"too long ({len(t)} > {MAX_KEY_TERM_LEN} chars): {t!r}")
        key = t.strip().lower()
        if key in seen:
            problems.append(f"duplicate: {t!r} (same as {seen[key]!r})")
        seen[key] = t
    return problems


def require_valid_key_terms(terms=None):
    """Terminal use: stop with a clear message if KEY_TERMS breaks AssemblyAI's limits."""
    problems = check_key_terms(KEY_TERMS if terms is None else terms)
    if problems:
        sys.exit("KEY_TERMS in live_sdk.py is not valid:\n  - " + "\n  - ".join(problems))


ENV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")


def load_env_file(path=ENV_FILE):
    """Read KEY=value lines from the .env file next to this script into os.environ.
    A variable already set in the terminal wins. The values are never printed."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                name, value = line.split("=", 1)
                name = name.strip()
                if name.lower().startswith("export "):
                    name = name[7:].strip()
                value = value.strip().strip('"').strip("'")
                if name and value and not os.environ.get(name):
                    os.environ[name] = value
    except FileNotFoundError:
        pass


load_env_file()
API_KEY = os.environ.get("ASSEMBLYAI_API_KEY")   # may be None: the app asks for it


def require_api_key():
    """Terminal use: stop with a clear message if no key is in .env / the environment."""
    if not API_KEY:
        sys.exit(f"No AssemblyAI key found. Open this file, put your key after the = sign "
                 f"and save:\n    {ENV_FILE}\n    ASSEMBLYAI_API_KEY=your_key")

SAMPLE_RATE = 16000
# PortAudio is not thread-safe while it starts up, opens devices or shuts down. With
# read-along the speaker capture and the mic capture run in two threads, so every
# PyAudio() / open / close / terminate goes through this lock (streams still run in parallel).
PA_LOCK = threading.RLock()
FRAMES_PER_BUFFER = 800  # 50 ms
SILENCE_WAIT = 0.1       # s without computer sound before that much silence is sent

logging.basicConfig(level=logging.WARNING)

# Turn on colour codes in older Windows consoles
if os.name == "nt" and sys.stdout is not None and sys.stdout.isatty():
    os.system("")   # only in a real terminal (the desktop app has no console)

GREY, RESET = "\033[90m", "\033[0m"
SAVE, RESTORE_CLEAR = "\0337", "\0338\033[J"

printed = {}       # turn_order -> number of locked words printed
shown_end = {}     # turn_order -> end time (ms) of the last word printed
finished = set()   # turns already completed
tail_shown = [False]


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def split_words(event):
    """Return (locked_words, live_words) for this turn update."""
    words = _get(event, "words") or []
    texts = [_get(w, "text", "") for w in words]
    if not words:
        return [], (_get(event, "transcript", "") or "").split()
    if _get(words[0], "word_is_final") is not None:
        n = 0
        for w in words:
            if not _get(w, "word_is_final"):
                break
            n += 1
        return texts[:n], texts[n:]
    return texts[:-1], texts[-1:]   # fallback: last word is still live


def new_locked_words(event, locked, done, shown_end):
    """Which of this turn's locked words are not on screen yet.

    `done` = how many locked words were taken so far, `shown_end` = end time (ms) of the
    last word shown (None = unknown). Returns (new_words, done, shown_end).

    Counting alone breaks when the final turn groups words differently from the
    earlier updates ("five hundred" -> "500"): words get skipped or shown twice. So
    when the words carry usable times, a word counts as already shown when its middle
    lies before the end of the last word shown. Without times it counts, as before."""
    words = (_get(event, "words") or [])[:len(locked)]
    times = []
    if len(words) == len(locked):
        for w in words:
            s, e = _get(w, "start"), _get(w, "end")
            if not isinstance(s, (int, float)) or not isinstance(e, (int, float)) or e < s:
                times = []
                break
            times.append((s, e))
    if times and (times[-1][1] <= 0 or any(a[0] > b[0] for a, b in zip(times, times[1:]))):
        times = []                               # all zero or out of order: not usable
    if not times or shown_end is None:
        new = locked[done:]
    else:
        first = next((i for i, (s, e) in enumerate(times) if (s + e) / 2 > shown_end), len(times))
        new = locked[first:]
    if times and (new or shown_end is not None):
        shown_end = max(shown_end or 0, times[-1][1])
    elif new and not times:
        shown_end = None                         # times unknown: count from here on
    return new, max(done, len(locked)), shown_end


def clear_tail():
    if tail_shown[0]:
        sys.stdout.write(RESTORE_CLEAR)
        tail_shown[0] = False


def on_begin(client, event: BeginEvent):
    print("Connected. Listening... (Ctrl+C to stop)\n")


def on_turn(client, event: TurnEvent):
    turn = _get(event, "turn_order", 0)
    if turn in finished:
        return  # duplicate formatted copy of a finished turn

    end = bool(_get(event, "end_of_turn"))
    locked, live = split_words(event)
    if end:
        locked, live = locked + live, []

    clear_tail()

    done = printed.get(turn, 0)
    new, printed[turn], shown_end[turn] = new_locked_words(event, locked, done, shown_end.get(turn))
    if new:
        sys.stdout.write(("" if done == 0 else " ") + " ".join(new))

    if end:
        sys.stdout.write("\n")
        finished.add(turn)
    elif SHOW_LIVE_WORD and live:
        sys.stdout.write(SAVE)
        space = " " if printed.get(turn, 0) else ""
        sys.stdout.write(space + GREY + " ".join(live) + RESET)
        tail_shown[0] = True

    sys.stdout.flush()


def on_terminated(client, event: TerminationEvent):
    clear_tail()
    print(f"\nSession ended: {event.audio_duration_seconds} s of audio")


def on_error(client, error: RealTimeError):
    clear_tail()
    print(f"\nError: {error}")


def list_microphones():
    """Full names of the microphones Windows offers (WASAPI inputs, no loopbacks)."""
    with PA_LOCK:
        return _list_microphones()


def _list_microphones():
    audio = pyaudio.PyAudio()
    try:
        wasapi = audio.get_host_api_info_by_type(pyaudio.paWASAPI)["index"]
        names = []
        for i in range(audio.get_device_count()):
            d = audio.get_device_info_by_index(i)
            if d["hostApi"] == wasapi and d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice"):
                if d["name"] not in names:
                    names.append(d["name"])
        return names
    except Exception:
        return []
    finally:
        audio.terminate()


def find_microphone(audio, name):
    """WASAPI input device whose name is `name` (or contains it, ignoring case)."""
    if not name:
        return None
    wasapi = audio.get_host_api_info_by_type(pyaudio.paWASAPI)["index"]
    devs = [audio.get_device_info_by_index(i) for i in range(audio.get_device_count())]
    devs = [d for d in devs if d["hostApi"] == wasapi and d["maxInputChannels"] > 0
            and not d.get("isLoopbackDevice")]
    for d in devs:
        if d["name"] == name:
            return d
    for d in devs:
        if name.lower() in d["name"].lower():
            return d
    return None


class Resampler:
    """16-bit chunks at `rate` Hz / `channels` -> 16 kHz mono 16-bit, chunk by chunk.

    Sound above 8 kHz is filtered out first (windowed-sinc low-pass). Without that
    filter it folds back into the speech band as distortion ("s", "f", "th" sounds,
    music, noise) and the speech engine guesses more words wrong. The filter state is
    kept between chunks, so chunk edges leave no clicks. Delay: TAPS/2 input samples
    (about 1.3 ms at 48 kHz). Numpy only."""
    TAPS = 127
    CUTOFF_HZ = 7000

    def __init__(self, rate, channels, out_rate=SAMPLE_RATE):
        self.rate, self.channels, self.out_rate = int(rate), max(1, int(channels)), int(out_rate)
        self.step = self.rate / self.out_rate
        if self.rate > self.out_rate:
            fc = self.CUTOFF_HZ / self.rate
            n = np.arange(self.TAPS) - (self.TAPS - 1) / 2
            h = 2 * fc * np.sinc(2 * fc * n) * np.blackman(self.TAPS)
            self.h = h / h.sum()
        else:
            self.h = None                       # upsampling / same rate: nothing to remove
        self.reset()

    def reset(self):
        """Forget the previous audio (after a gap filled with silence)."""
        self.hist = np.zeros(self.TAPS - 1 if self.h is not None else 0)
        self.last = 0.0      # last filtered sample of the previous chunk
        self.pos = 1.0       # where the next output sample lies, counted from `last`

    def process(self, data):
        pcm = np.frombuffer(data, dtype=np.int16)
        if self.channels == 1 and self.rate == self.out_rate:
            return bytes(data)
        if self.channels > 1:
            pcm = pcm[:len(pcm) - len(pcm) % self.channels].reshape(-1, self.channels).mean(axis=1)
        else:
            pcm = pcm.astype(np.float64)
        if self.rate == self.out_rate:
            out = pcm
        else:
            if self.h is not None:
                x = np.concatenate((self.hist, pcm))
                pcm = np.convolve(x, self.h, mode="valid")      # one output per input sample
                self.hist = x[len(x) - (self.TAPS - 1):]
            z = np.concatenate(([self.last], pcm))
            at = np.arange(self.pos, len(z) - 1 + 1e-9, self.step)
            out = np.interp(at, np.arange(len(z)), z)
            self.pos = (at[-1] + self.step if len(at) else self.pos) - (len(z) - 1)
            self.last = z[-1]
        return np.clip(np.rint(out), -32768, 32767).astype(np.int16).tobytes()


def _to_16k_mono(data, channels, rate):
    """One-off conversion of a whole buffer (streams use a Resampler per stream)."""
    return Resampler(rate, channels).process(data)


def microphone_stream(device_name=None):
    """16 kHz mono 16-bit audio from a microphone: `device_name` (see MIC_DEVICE),
    or the Windows default microphone when empty / not found."""
    with PA_LOCK:
        audio = pyaudio.PyAudio()
        try:
            dev = find_microphone(audio, device_name)
        except Exception:
            dev = None
        if device_name and dev is None:
            print(f"Microphone {device_name!r} not found - using the Windows default microphone.")
        try:
            if dev is None:
                stream = audio.open(format=pyaudio.paInt16, channels=1, rate=SAMPLE_RATE,
                                    input=True, frames_per_buffer=FRAMES_PER_BUFFER)
                rate, channels, frames = SAMPLE_RATE, 1, FRAMES_PER_BUFFER
            else:
                rate = int(dev["defaultSampleRate"])
                channels = max(1, min(2, int(dev["maxInputChannels"])))
                frames = int(rate * 0.05)                       # 50 ms
                print(f"Microphone: {dev['name']}")
                stream = audio.open(format=pyaudio.paInt16, channels=channels, rate=rate, input=True,
                                    input_device_index=dev["index"], frames_per_buffer=frames)
        except Exception:
            audio.terminate()
            raise
    resampler = Resampler(rate, channels)
    try:
        while True:
            data = stream.read(frames, exception_on_overflow=False)
            yield data if dev is None else resampler.process(data)
    finally:
        with PA_LOCK:
            stream.stop_stream()
            stream.close()
            audio.terminate()


def find_loopback(audio):
    """Find the 'loopback' version of your default speakers/headphones."""
    wasapi = audio.get_host_api_info_by_type(pyaudio.paWASAPI)
    speakers = audio.get_device_info_by_index(wasapi["defaultOutputDevice"])
    if speakers.get("isLoopbackDevice"):
        return speakers
    for dev in audio.get_loopback_device_info_generator():
        if speakers["name"] in dev["name"]:
            return dev
    sys.exit("Could not find a loopback device for your speakers. "
             "Run:  python -m pyaudiowpatch  to list devices.")


def computer_audio_stream():
    """Capture what your computer is playing, convert to 16 kHz mono 16-bit."""
    q = queue.Queue()

    def callback(in_data, frame_count, time_info, status):
        q.put(in_data)
        return (None, pyaudio.paContinue)

    # Windows occasionally refuses to start the loopback for a moment
    # ("Unanticipated host error"), e.g. right after it was closed while a mic
    # opens. Try again after a short pause before giving up.
    for attempt, pause in enumerate((0.25, 0.5, 1.0, 2.0, None)):
        with PA_LOCK:
            audio = pyaudio.PyAudio()
            try:
                dev = find_loopback(audio)
                rate = int(dev["defaultSampleRate"])
                channels = max(1, int(dev["maxInputChannels"]))
                chunk = int(rate * 0.05)  # 50 ms
                if attempt == 0:
                    print(f"Capturing computer audio from: {dev['name']}")
                stream = audio.open(format=pyaudio.paInt16, channels=channels, rate=rate,
                                    input=True, input_device_index=dev["index"],
                                    frames_per_buffer=chunk, stream_callback=callback)
                stream.start_stream()
                break
            except OSError:
                audio.terminate()
                if pause is None:
                    raise
            except BaseException:
                audio.terminate()
                raise
        time.sleep(pause)

    resampler = Resampler(rate, channels)
    # Windows sends nothing when no sound is playing. Fill the gap with silence of the
    # same length as the wait (100 ms per 100 ms), so AssemblyAI hears pauses at their
    # real length: it ends the turn (grey words turn white) on time, not twice as late.
    silence = np.zeros(int(SAMPLE_RATE * SILENCE_WAIT), dtype=np.int16).tobytes()
    try:
        while True:
            try:
                data = q.get(timeout=SILENCE_WAIT)
            except queue.Empty:
                resampler.reset()        # the next sound starts fresh after the gap
                yield silence
                continue
            yield resampler.process(data)
    finally:
        with PA_LOCK:
            stream.stop_stream()
            stream.close()
            audio.terminate()


def main():
    require_valid_key_terms()
    require_api_key()
    client = RealTimeTranscriber(
        RealTimeTranscriberOptions(api_key=API_KEY,
                                   api_host="streaming.assemblyai.com")
    )
    client.on(RealTimeEvents.Begin, on_begin)
    client.on(RealTimeEvents.Turn, on_turn)
    client.on(RealTimeEvents.Termination, on_terminated)
    client.on(RealTimeEvents.Error, on_error)

    client.connect(
        RealTimeParameters(
            sample_rate=SAMPLE_RATE,
            speech_model=SPEECH_MODEL,
            mode=MODE,
            prompt=TOPIC_PROMPT,
            keyterms_prompt=KEY_TERMS,
        )
    )
    try:
        source = computer_audio_stream() if AUDIO_SOURCE == "computer" else microphone_stream()
        client.stream(source)
    except KeyboardInterrupt:
        pass
    finally:
        client.disconnect(terminate=True)


if __name__ == "__main__":
    main()