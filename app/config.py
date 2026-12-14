"""Central configuration. Everything is read from environment variables (or a .env file).

All defaults point at free-tier services:
  * LLM  : Groq (free API key)  | Gemini (free API key) | Ollama (local, no key)
  * STT  : Groq Whisper (same free Groq key) -> browser Web Speech API fallback
  * TTS  : edge-tts (no key)                  -> browser speechSynthesis fallback
  * DB   : SQLite file (or any Postgres URL, e.g. Neon free tier)
"""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# provider -> (OpenAI-compatible base URL, env var holding the key, default chat model)
PROVIDERS = {
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY",
               os.getenv("GEMINI_MODEL", "gemini-3.5-flash")),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
                   os.getenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")),
    "ollama": ("http://localhost:11434/v1", None, "qwen2.5:7b"),
}

# Gemini 3.x flash models think by default and can take >60 s; "low" keeps them at a few seconds.
GEMINI_REASONING_EFFORT = os.getenv("GEMINI_REASONING_EFFORT", "low")

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").lower()
_base, _key_env, _model = PROVIDERS.get(LLM_PROVIDER, PROVIDERS["groq"])
LLM_BASE_URL = os.getenv("LLM_BASE_URL", _base)
LLM_API_KEY = os.getenv(_key_env, "") if _key_env else "ollama"
LLM_MODEL = os.getenv("LLM_MODEL", _model)
# Entries are provider or provider:model (each Groq model has its own daily quota).
# Tried in order when the primary provider fails (rate limit, outage, retired model). Providers without a key are skipped.
LLM_FALLBACKS = [p.strip().lower() for p in os.getenv("LLM_FALLBACKS", "groq:openai/gpt-oss-20b,gemini,openrouter").split(",") if p.strip()]

# Speech-to-text uses Groq's free Whisper endpoint when a Groq key exists.
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
STT_MODEL = os.getenv("STT_MODEL", "whisper-large-v3-turbo")

TTS_ENABLED = os.getenv("TTS_ENABLED", "1") == "1"
TTS_VOICES = {
    "hi": os.getenv("TTS_VOICE_HI", "hi-IN-SwaraNeural"),
    "en": os.getenv("TTS_VOICE_EN", "en-IN-NeerjaNeural"),
}

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(ROOT / 'data' / 'mannsaathi.db').as_posix()}")
KNOWLEDGE_DIR = ROOT / "knowledge"
UPLOAD_DIR = ROOT / "data" / "uploads"

# Vector store: Qdrant local mode (a folder) by default; set QDRANT_URL (+ key) for Qdrant Cloud's free cluster.
QDRANT_URL = os.getenv("QDRANT_URL", "")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY", "")
QDRANT_PATH = Path(os.getenv("QDRANT_PATH", str(ROOT / "data" / "qdrant")))
EMBED_MODEL = os.getenv("EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
EMBED_DIM = int(os.getenv("EMBED_DIM", "384"))
STATIC_DIR = ROOT / "static"
