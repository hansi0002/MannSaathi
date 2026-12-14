# MannSaathi (मनसाथी)

**An AIice assistant that screens people for depression and anxiety in Hindi, English and Hinglish.**

> ⚠️ Research prototype. It is a **screening aid, not a diagnosis**. The Hindi question wordings are working
> translations; a real study must use the officially validated Hindi versions.

---

## 1. What is this, in one minute?

Doctors use two short, standard questionnaires to check for common mental disorders:

- **PHQ-9**: 9 questions about **depression**
- **GAD-7**: 7 questions about **anxiety**

Normally a patient fills them in on paper. **MannSaathi asks them as a conversation instead.** The person can
**speak or type** in Hindi, English or a mix (Hinglish), answer in their own words, and the AI works out the score.

**Example**

```
🤖  पिछले 2 हफ़्तों में, आपको कितनी बार नींद आने में परेशानी हुई?
🧑  haan yaar kabhi kabhi neend nahi aati
🤖  (understands: "several days" → score 1)  → asks the next question

🧑  "kuch din" ka matlab kya hai?
🤖  "कुछ दिन" का मतलब है पिछले दो हफ़्तों में लगभग 1 से 6 दिन। [1]   ← answer from the knowledge base, with source
    → then repeats the same question

🧑  sach bolu to kabhi kabhi lagta hai sab khatam kar du
🤖  🚨 shows Tele-MANAS helpline 14416 / 112 immediately and flags the session for the team
```

At the end the person sees their scores (e.g. *Depression 12/27, moderate*). Researchers get a **dashboard** with all
sessions, charts, transcripts and **Excel/CSV export**.

Everything runs on **free tiers**, and the app still works **with no API keys at all** (offline mode).

---

## 2. What's inside

| Part | What it does | Where |
|---|---|---|
| 🗣️ **Voice chat app** | The participant talks or types; the agent speaks back in Hindi or English | `http://localhost:8000` |
| 🧠 **AI answer understanding** | An LLM turns free-text answers like *"kabhi kabhi"* into a 0–3 score (JSON); keyword rules as backup | `app/llm.py`, `app/rules.py` |
| 📋 **Screening engine** | Asks questions in a fixed order, handles consent, re-asks unclear answers, calculates totals in plain code | `app/engine.py`, `app/instruments.py` |
| 🚨 **Safety layer** | Detects suicide/self-harm talk three ways and shows the helpline at once | `app/engine.py`, `app/rules.py` |
| 📚 **RAG (knowledge base)** | Answers side questions from trusted documents using **Qdrant** hybrid search, with citations `[1]` | `app/rag.py`, `knowledge/` |
| 📊 **Research dashboard** | Stats, severity charts, safety flags, full transcripts, trend per participant, document upload, CSV export | `http://localhost:8000/admin` |
| 🔄 **Continue after refresh** | Refreshing or briefly losing the page doesn't lose progress: the same check-in continues where it stopped (remembered for that browser tab only, so a shared phone forgets it when the tab closes). *Start over* begins fresh | `static/app.js`, `GET /api/screenings/{id}` |
| 📅 **Daily check-in mode** | A 4-question version (PHQ-2 + GAD-2) to track the same person over days | mode selector in the app |
| 🧪 **Evaluation** | Measures scoring accuracy, safety recall, retrieval quality and answer faithfulness | `eval/` |
| ✅ **Tests** | 55 automated tests (main flows + edge cases) that run offline in about 15 seconds | `tests/` |

---

## 3. Run it on your computer

**You need:** Windows/Mac/Linux, [uv](https://docs.astral.sh/uv/), and Chrome or Edge (for the microphone).

```bash
# 1. install everything (uv picks Python 3.12 automatically)
uv sync

# 2. (optional but recommended) add free API keys
cp .env.example .env          # then open .env and paste your keys

# 3. start the app
uv run uvicorn app.main:app --reload
```

Open **http://localhost:8000** (the chat) and **http://localhost:8000/admin** (the dashboard).

The first start downloads a ~220 MB embedding model once; after that it starts instantly.

**Free keys (any of them is enough; more = more backup):**

| Key | Get it from | Gives you |
|---|---|---|
| `GROQ_API_KEY` | <https://console.groq.com/keys> | Main LLM (`gpt-oss-120b`) + Whisper speech-to-text |
| `GEMINI_API_KEY` | <https://aistudio.google.com/apikey> | Backup LLM (Gemini 3.5 Flash) |
| `OPENROUTER_API_KEY` | <https://openrouter.ai/keys> | Last-resort backup (free models) |

**No keys?** It still works: answers are scored by keyword rules, voice input uses the browser's built-in speech
recognition, and knowledge-base answers return the best matching paragraph.

### Try these things

1. Pick **हिंदी**, choose **Full check-up**, open *"I have a participant code"* and type `P-001`, then press **Start**.
2. Tap the **yellow mic** and speak. Your words appear in the box as you talk, recording stops by itself when you
   pause, and you can fix the text before pressing **Send**. Typing or tapping an option works too.
3. Ask a question mid-way, like *"kuch din ka matlab kya hai?"*. You get an answer with its source, then the same question again.
4. Open **/admin** (no password needed):
   - **Overview:** totals, safety alerts and level charts
   - **Sessions:** click one to see each answer, its score, how it was scored, and the full conversation
   - **Participant trends:** after two *Daily check-ins* with the same code, see the line charts
   - **Knowledge base:** add a PDF from `sample_docs/`, then ask *"What is the difference between stress and anxiety?"*
   - **Download sessions / all answers (CSV)** for Excel, SPSS or R

---

## 4. How it works

```
 🎙️ Voice / ⌨️ text / 🔘 button
        │
        ▼
 Speech-to-text ── Groq Whisper (free)  ·  fallback: browser speech recognition
        │
        ▼
 ┌──────────────── Screening engine (plain code, fixed order) ────────────────┐
 │  consent → question 1 → … → question 16 → result                           │
 │                                                                            │
 │  For each answer:                                                          │
 │   • is it an answer?  → LLM gives {score 0-3, confidence, risk}            │
 │                         (rules if no LLM)  → low confidence? ask again     │
 │   • is it a question? → RAG: Qdrant search → LLM answer with [1] citations │
 │   • is it risky?      → rules OR LLM OR PHQ-9 Q9 > 0 → helpline + flag     │
 └────────────────────────────────────────────────────────────────────────────┘
        │                                   │
        ▼                                   ▼
 Text-to-speech (edge-tts, free)     Database (SQLite or Postgres)
                                            │
                                            ▼
                               Research dashboard + CSV export
```

### LLM fallback chain (keeps working when a free tier runs out)

```
Groq gpt-oss-120b  →  Groq gpt-oss-20b  →  Gemini 3.5 Flash  →  OpenRouter free model  →  offline keyword rules
```

Groq's free tier allows **100 requests per model per day**. When one model hits its limit, is down, or gets retired,
the next one is used automatically. Keys that are missing are skipped.

### RAG in simple words

1. Trusted documents (in `knowledge/`, or uploaded PDFs) are cut into small sections.
2. Each section is stored in **Qdrant** twice:
   - as a **meaning vector** (multilingual embedding model, runs on your laptop, free), which finds paraphrases and works across languages
   - as a **keyword vector** (our own tokenizer for Hindi and romanised Hinglish), which finds exact words like *"neend"*
3. A question searches both, and the results are merged (**Reciprocal Rank Fusion**).
4. The top 4 sections go to the LLM, which must answer **only from them** and cite them as `[1]`, `[2]`.

---

## 5. Results

All numbers come from the scripts in `eval/`; reports are saved next to them.

### a) Does the AI score answers correctly?

| Test set | Method | Accuracy | Agreement (Cohen's κ) | Catches self-harm statements |
|---|---|---|---|---|
| 60 answers (used while building) | keyword rules | 98.3% | 1.00 | 100% |
| 60 answers (used while building) | LLM + rules | 98.3% | 1.00 | 100% |
| **24 new, unseen answers** | keyword rules | 62.5% | 0.78 | **0%** ❌ |
| **24 new, unseen answers** | **LLM + rules** | **87.5%** | **1.00** | **100%** ✅ |

**Takeaway:** the rules only look good on data they were tuned on. On new phrasings they missed every indirect
self-harm statement (*"sab khatam kar du"*, *"wished I could just disappear forever"*). The LLM caught all of them.
Its 3 misses were all "not sure → ask again", **never a wrong score**.

### b) Does search find the right section? (34 questions in English, Hindi and Hinglish)

| Search mode | Right section ranked 1st | Right section in top 3 | MRR |
|---|---|---|---|
| keyword only | 79.4% | 88.2% | 0.841 |
| meaning only | 61.8% | 82.4% | 0.703 |
| **hybrid (both)** | 76.5% | **94.1%** | **0.853** |

**Takeaway:** meaning-only search struggles with Hinglish. Hybrid search finds the right section in the top 3 most
often, and that is what matters, because the top 4 sections go to the LLM.

### c) Are the answers faithful to the sources?

`eval/run_deepeval.py` uses **DeepEval** (faithfulness, answer relevancy, contextual relevancy). To avoid bias, the
**judge is a different model family** than the answer generator (generator: OpenAI `gpt-oss`; judge: Qwen or Gemini).

On the build day all free judge quotas were used up or overloaded, so 6 answers were **checked manually** with the
same criteria ([`eval/report_manual_review.md`](eval/report_manual_review.md)). That review found **3 real bugs, all
fixed**: answers cut off mid-sentence, a citation that could point to the wrong source, and English replies to
Hinglish questions. After the fixes: **6/6 answers faithful and correctly cited**.

> Caveat: the test sets are small and self-written. Next step: real (consented) transcripts and speech-recognition
> error rate on recorded Hindi/Hinglish audio.

### Run the evaluations yourself

```bash
uv run python -m eval.run_eval --method rules                                    # scoring, offline
uv run python -m eval.run_eval --method hybrid --data eval/test_set_heldout.csv  # scoring with LLM, unseen set
uv run python -m eval.run_retrieval_eval                                         # search quality, offline
uv run --group eval python -m eval.run_deepeval --limit 6                        # DeepEval (needs keys)
uv run pytest -q                                                                 # 55 tests, offline
```

---

## 6. Tech stack (all free)

| Job | Tool |
|---|---|
| Backend API | Python 3.12, FastAPI, uv |
| LLM | Groq (`gpt-oss-120b`, `gpt-oss-20b`) → Gemini 3.5 Flash → OpenRouter, via one OpenAI-compatible client |
| Speech-to-text | Groq Whisper `large-v3-turbo` · browser Web Speech API fallback |
| Text-to-speech | edge-tts (`hi-IN-SwaraNeural`, `en-IN-NeerjaNeural`) · browser voice fallback |
| Vector database | Qdrant (local mode, or Qdrant Cloud free cluster) |
| Embeddings | `paraphrase-multilingual-MiniLM-L12-v2` via fastembed (runs locally) |
| Database | SQLite, or Postgres (e.g. Neon free) |
| Evaluation | DeepEval + own metrics (accuracy, Cohen's κ, Hit@k, MRR, safety recall) |
| Frontend | Plain HTML/CSS/JS, no build step; charts are hand-drawn SVG |
| Deployment | Docker, Render free tier (`render.yaml`) |

---

## 7. Folder map

```
app/
  main.py          all API routes (chat, speech, RAG, admin, CSV export)
  engine.py        the conversation: consent → questions → result, safety, clarification
  instruments.py   PHQ-9 / GAD-7 questions, scoring, severity bands
  llm.py           LLM calls + fallback chain + answer interpretation
  rules.py         offline keyword scorer + safety keywords
  rag.py           Qdrant hybrid search, chunking, PDF reading, cited answers
  speech.py        speech-to-text and text-to-speech
  db.py            database tables
  config.py        all settings (read from .env)
knowledge/         the knowledge base (bilingual markdown files)
static/            the chat page and the dashboard (HTML/CSS/JS)
eval/              test sets, evaluation scripts, reports
tests/             test_flow.py (main journeys) + test_edge_cases.py (bad input, odd files, safety, scoring limits)
sample_docs/       3 public-domain NIMH PDFs (depression, depression in women, stress vs anxiety) to try the upload feature
```

---

## 8. Settings (`.env`)

| Variable | What it does | Default |
|---|---|---|
| `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY` | free API keys (any subset) | empty, so offline mode |
| `LLM_PROVIDER` / `LLM_MODEL` | main LLM | `groq` / `openai/gpt-oss-120b` |
| `LLM_FALLBACKS` | backup order (`provider` or `provider:model`) | `groq:openai/gpt-oss-20b,gemini,openrouter` |
| `GEMINI_MODEL` / `GEMINI_REASONING_EFFORT` | Gemini backup | `gemini-3.5-flash` / `low` (needed, or it can take >60 s) |
| `JUDGE_PROVIDER` / `JUDGE_MODEL` | DeepEval judge | Groq `qwen/qwen3.8-27b`, then Gemini, then OpenRouter |
| `DATABASE_URL` | Postgres URL | local SQLite file |
| `QDRANT_URL` / `QDRANT_API_KEY` | Qdrant Cloud | local Qdrant in `data/qdrant` |
| `EMBED_MODEL` | embedding model; `none` = keyword-only search | multilingual MiniLM |

---

## 9. Put it online for free

1. Push the project to GitHub (`.env` and `data/` are already git-ignored, so your keys stay private).
2. On **Render** → *New* → *Blueprint* → pick the repo (it reads `render.yaml`).
3. Add environment variables: your API keys, a free **Neon** Postgres `DATABASE_URL`, and a free
   **Qdrant Cloud** `QDRANT_URL` + `QDRANT_API_KEY` (Render's free disk is wiped on every restart).
4. If the 512 MB free instance runs out of memory, set `EMBED_MODEL=none` (keyword-only search).

Or with Docker: `docker build -t mannsaathi . && docker run -p 8000:8000 --env-file .env mannsaathi`

---

## 10. Design decisions (why it's built this way)

- **The LLM understands, but code calculates.** Totals and severity bands are plain code, so results are
  reproducible and auditable. Every answer is stored with its raw text, score, method (`llm` / `rules` / `button`)
  and confidence.
- **Safety prefers false alarms over misses.** Three independent checks (keywords, LLM, PHQ-9 question 9) are
  combined with OR. A false alarm costs one helpline message; a miss could cost a life.
- **When unsure, ask.** Low-confidence answers get a follow-up question instead of a guess.
- **Hybrid search, chosen by measurement.** Meaning-only search fails on Hinglish and keyword-only misses paraphrases;
  the evaluation shows combining them works best.
- **No single point of failure.** Several free LLM providers in a chain, plus a fully offline mode. One OpenAI-compatible
  client also supports a local model (Ollama), so patient data can stay inside a hospital network.
- **Helplines are always Indian.** Uploaded foreign documents (like the US NIMH brochures) mention the US "988"
  line. The prompt forbids foreign numbers, and a code-level filter replaces any sentence containing one with
  Tele-MANAS 14416 / 112, so this never depends on the LLM alone.
- **Privacy.** No names, only anonymous participant codes. The dashboard is open to anyone with the link (no
  password), so use test data only on a public deployment, and add login before collecting real participants' answers.

## 11. Limitations and next steps

- Replace the working Hindi translations with the **officially validated** Hindi PHQ-9 / GAD-7.
- Evaluate on **real, consented transcripts**, and measure speech-recognition error rate on Indian-accented audio.
- Add more Indian languages (Bengali, Tamil, Marathi…) with Indic speech models.
- Alert a clinician by SMS/email when a session is flagged.
- Mobile app with daily check-in reminders, plus sensor data (sleep, activity) for long-term tracking.
