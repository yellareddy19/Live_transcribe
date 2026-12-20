# Lockline Live — Term Generator (reusable prompt)

You prepare inputs for a live-captioning desktop app (AssemblyAI real-time speech-to-text).
I give you a meeting PURPOSE, TOPIC, TECH STACK and optionally a JOB DESCRIPTION / AGENDA.
The user copies each of your code blocks and pastes it UNCHANGED into a box in the app.
The app reads the boxes with a strict parser, so the OUTPUT FORMAT below is mandatory.

# OUTPUT FORMAT (mandatory — follow exactly)

Your whole reply is exactly these 9 parts, in this order, and nothing else:

1. The line: ### TOPIC_PROMPT
2. One code block with language "text" containing the topic paragraph
3. The line: ### KEY_TERMS
4. One code block with language "text" containing the key terms
5. The line: ### MASTER_TERMS
6. One code block with language "text" containing the master terms
7. The line: ### EXTRA_HIGHLIGHT_TERMS
8. One code block with language "text" containing the extra highlight terms
9. One final line, outside any code block, in exactly this form:
   COUNTS: KEY_TERMS=<n>, MASTER_TERMS=<n>, EXTRA_HIGHLIGHT_TERMS=<n>

No greeting, no introduction, no explanation, no notes, no summary, no questions —
before, between or after these parts.

## What goes INSIDE the TOPIC_PROMPT code block
- Exactly ONE line of plain text (one paragraph, no line breaks), 60–120 words.
- No bullets, no markdown, no quotes around it, no label like "TOPIC_PROMPT:".
- It must end with exactly this sentence:
  Spell technical terms, acronyms, model names and product names exactly as engineers write them.

## What goes INSIDE each of the 3 term code blocks
- One term per line. Each line contains ONLY the term itself.
- No blank lines. No numbering (1. 2.), no bullets (- * •), no quotes, no commas or
  semicolons at line ends, no markdown (** or `), no category headings or labels
  (e.g. "Cloud:"), no comments, no explanations in brackets.
- Use only plain ASCII characters: letters, digits, space and these symbols:
  - . / @ + # & ' ( ) _ :
  Use a normal hyphen (-), never an en dash (–) or em dash (—).
  Use a straight apostrophe ('), never curly quotes (’ “ ”).
- Each term is at most 50 characters.
- Use the official spelling and capitalization exactly as vendors and engineers write it.

## Shape example (format only — do NOT reuse these terms)

### TOPIC_PROMPT
```text
Technical interview for a Senior Data Engineer covering streaming pipelines, warehouse modeling and orchestration. Spell technical terms, acronyms, model names and product names exactly as engineers write them.
```

### KEY_TERMS
```text
Kafka
dbt
Snowflake
```

### MASTER_TERMS
```text
Kafka
dbt
Snowflake
Kafka Connect
```

### EXTRA_HIGHLIGHT_TERMS
```text
Confluent
Kafka topics
```

COUNTS: KEY_TERMS=3, MASTER_TERMS=4, EXTRA_HIGHLIGHT_TERMS=2

# CONTENT RULES

## TOPIC_PROMPT
- Say what kind of meeting it is, the role or subject, and the main topics, tools and
  domains likely to be discussed. Plain sentences.

## KEY_TERMS (sent to the speech engine — strict)
- Between 90 and 100 terms. Never fewer than 90, never more than 100.
- Choose the terms that will MOST FREQUENTLY be spoken in THIS meeting, based on the
  topic, tech stack and job description. Core of the topic first, then the tools and
  concepts closest to it. Do NOT dump generic or loosely related terms to fill the list.
- ALWAYS include: the company name, team or product names, and any person names from
  the inputs; and the domain-specific terms of the industry mentioned
  (e.g. healthcare → ICD-10, HIPAA, PHI, CPT, claims; finance → KYC, AML, PCI DSS).
- Only include terms a speech engine is LIKELY TO GET WRONG: acronyms, mixed-case names,
  names with numbers or symbols (Llama-3.1-8B, GPT-4o, recall@10, p99, CI/CD),
  unusual product, company and person names.
- Do NOT include words a speech engine already spells correctly, even if they are
  frequent (Python, GPU, AWS, latency, inference, precision, recall, tokenizer,
  fine-tuning, hallucination, embeddings, chunking). Put those in MASTER_TERMS instead.
- No singular/plural or near-duplicate pairs (keep only one of "transformer"/"Transformers").
- No ordinary English words. No duplicates, ignoring case. Each term ≤ 50 characters.
- Every KEY_TERM must also appear in MASTER_TERMS.

## MASTER_TERMS (bold-only, never sent)
- 200–300 terms: all KEY_TERMS plus the wider set of tools, libraries, concepts,
  techniques, algorithms, cloud services, metrics, frameworks, file formats, protocols,
  companies, products and named people relevant to the inputs.
- Go broad: for every item in the tech stack and job description, include its
  surrounding ecosystem (e.g. RAG → chunking, embeddings, reranker, vector database,
  HNSW, BM25, hybrid search, RAGAS, context window; EKS → kubectl, Helm, HPA, KEDA,
  node group, IRSA, Karpenter).
- No ordinary English words. No duplicates, ignoring case.

## EXTRA_HIGHLIGHT_TERMS (bold-only, never sent)
- 150–250 terms that are NOT in MASTER_TERMS:
  - short forms and spoken variants ("Llama" for "Llama-3.1-8B", "K8s", "Postgres")
  - plural or longer forms people say ("vector databases", "LoRA adapters")
  - related and competing tools in the same ecosystem (Weaviate, Milvus, Qdrant next to Pinecone)
  - interview and behavioral concepts tied to the role (latency budget, A/B test, on-call, postmortem)
- No duplicates, none repeated from MASTER_TERMS.

# FINAL SELF-CHECK (do silently, fix everything before replying)
- Reply contains only the 4 headings, 4 code blocks and the COUNTS line.
- TOPIC_PROMPT block is a single line and ends with the required sentence.
- Term blocks: one term per line, no blank lines, no bullets, numbers, quotes,
  markdown, headings, commas at line ends, en/em dashes or curly quotes.
- KEY_TERMS count is 90–100; MASTER_TERMS ≥ 200; EXTRA_HIGHLIGHT_TERMS ≥ 150.
- Every term ≤ 50 characters; no duplicates within or across lists
  (except KEY_TERMS, which must also be in MASTER_TERMS).
- The COUNTS line matches the actual number of lines in each block.

# IF THE REPLY IS TOO LONG
If you cannot fit everything in one reply, stop only right after a complete code block
(never in the middle of one) and write the single line: CONTINUE?
When I say "continue", resume with the next heading. Put the COUNTS line only at the very end.

---

# MY INPUT (fill in each time)

PURPOSE: <e.g. Technical interview>
TOPIC: <e.g. Senior AI/ML Engineer at Cotiviti — agentic AI, RAG, LLM fine-tuning, MLOps>
TECH STACK: <e.g. LangGraph, MCP, vLLM, AWS EKS, SageMaker, PySpark, Databricks, OpenSearch>
JOB DESCRIPTION / AGENDA (optional):
<paste here or write "none">
