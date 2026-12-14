"""Speech in and out, free tier only.

STT: Groq's hosted Whisper (free key). If unavailable the browser uses the Web Speech API.
TTS: edge-tts (Microsoft Edge read-aloud voices, no key). If it fails the browser speaks.
"""
import io
import logging

from . import config

log = logging.getLogger("mannsaathi.speech")

try:
    from openai import OpenAI

    _stt = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=config.GROQ_API_KEY, timeout=30) \
        if config.GROQ_API_KEY else None
except Exception:  # pragma: no cover
    _stt = None


def stt_available() -> bool:
    return _stt is not None


def transcribe(audio: bytes, filename: str, lang: str | None) -> str:
    kwargs = {"language": lang} if lang in ("en", "hi") else {}
    out = _stt.audio.transcriptions.create(model=config.STT_MODEL, file=(filename, io.BytesIO(audio)),
                                           temperature=0, **kwargs)
    return out.text.strip()


async def synthesize(text: str, lang: str) -> bytes:
    import edge_tts

    voice = config.TTS_VOICES.get(lang, config.TTS_VOICES["en"])
    buf = bytearray()
    async for chunk in edge_tts.Communicate(text, voice).stream():
        if chunk["type"] == "audio":
            buf.extend(chunk["data"])
    if not buf:
        raise RuntimeError("edge-tts returned no audio")
    return bytes(buf)
