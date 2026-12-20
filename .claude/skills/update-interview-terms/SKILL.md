---
name: update-interview-terms
description: Re-tune the caption box for a new interview or meeting - rewrite TOPIC_PROMPT, pick the 100 most valuable KEY_TERMS and extend the highlight list in live_sdk.py from a job description, resume or topic list. Use when the user pastes a JD / topic list or asks to update the prompt, key terms or bold words.
---

# Update interview terms

Edit only the "EDIT BEFORE EACH MEETING" block of `live_sdk.py`.

## 1. TOPIC_PROMPT
- One short paragraph, no keyword lists: the role, then the main topics as a sentence.
- Always end with: `Spell technical terms, acronyms, model names and product names exactly as engineers write them.`

## 2. KEY_TERMS (sent to AssemblyAI)
- **Max 100 terms, each ≤ 50 characters, no duplicates (case-insensitive).**
  `check_key_terms()` stops the app at start-up if these are broken.
- Prioritise words a speech engine is likely to mishear:
  unusual product names, acronyms (HNSW, RRF, KEDA), model names with numbers
  (Llama-3.1-8B, Mistral-7B, GPT-4o), CamelCase (LangGraph, vLLM, OpenSearch),
  company names that sound like common words.
- Skip plain English words the engine already gets right (e.g. "pipeline", "team").
- Terms that never get said can hurt accuracy: drop topics that won't come up.

## 3. Highlight list (bolding only, never sent)
- Add every term from the user's list to `MASTER_TERMS`; useful extras
  (synonyms, short forms like "Llama", plural-free forms) go in `EXTRA_HIGHLIGHT_TERMS`.
- No limit. Matching ignores case and punctuation (`Llama-3.1-8B` matches
  "Llama 3.1 8B"), and a trailing "s" on the last word (LLMs -> LLM).
- Never add filler or common words (so, like, team, the) — they would be bolded everywhere.

## 4. Verify

```powershell
.venv\Scripts\python.exe -c "import os; os.environ.setdefault('ASSEMBLYAI_API_KEY','x'); import live_sdk as c; print(len(c.KEY_TERMS), max(map(len, c.KEY_TERMS)), len(c.HIGHLIGHT_TERMS))"
.venv\Scripts\python.exe test_bolding.py
```

`test_bolding.py` checks the key-term limits and that every key term is also in
`MASTER_TERMS`; keep that true. Report the term counts to the user.
