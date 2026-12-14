"""LLM layer. Any OpenAI-compatible endpoint works (Groq, Gemini, Ollama).

The LLM has two narrow jobs:
  1. interpret(): map a free-text / code-mixed answer onto the 0-3 frequency scale (JSON out)
  2. grounded_answer(): answer a respondent's question using retrieved knowledge (RAG)
It never computes totals, never diagnoses, and its risk flag is OR-ed with the keyword rules.
"""
import json
import logging
import os
import re

from . import config, rules

log = logging.getLogger("mannsaathi.llm")

from openai import BadRequestError, OpenAI


def build_chain(primary: str, primary_model: str, fallbacks: list[str]) -> list[dict]:
    """[{provider, model, client}] in priority order; providers without an API key are skipped."""
    chain, seen = [], set()
    for i, entry in enumerate([f"{primary}:{primary_model}", *fallbacks]):
        name, _, model_override = entry.partition(":")
        if entry in seen or name not in config.PROVIDERS:
            continue
        seen.add(entry)
        base, key_env, default_model = config.PROVIDERS[name]
        key = os.getenv(key_env, "") if key_env else "ollama"
        if not key:
            continue
        if i == 0 and primary == config.LLM_PROVIDER:
            base = config.LLM_BASE_URL
        extra = {"reasoning_effort": config.GEMINI_REASONING_EFFORT} if name == "gemini" else {}
        chain.append({"provider": name, "model": model_override or default_model, "extra": extra,
                      "client": OpenAI(base_url=base, api_key=key, timeout=30, max_retries=1)})
    return chain


CHAIN = build_chain(config.LLM_PROVIDER, config.LLM_MODEL, config.LLM_FALLBACKS)
last_used: dict = {}


def available() -> bool:
    return bool(CHAIN)


def chain_info() -> list[str]:
    return [f"{c['provider']}:{c['model']}" for c in CHAIN]


def complete(chain: list[dict], messages: list[dict], json_mode: bool, max_tokens: int = 300) -> str:
    """Try each provider in order; move to the next on rate limits, outages or retired models."""
    errors = []
    for c in chain:
        kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
        extra = c.get("extra", {})
        for attempt in (1, 2):
            try:
                resp = c["client"].chat.completions.create(model=c["model"], messages=messages, temperature=0,
                                                           max_tokens=max_tokens, **kwargs, **extra)
                text = resp.choices[0].message.content or ""
                if not text.strip():
                    raise RuntimeError("empty response")
                last_used.update(provider=c["provider"], model=c["model"])
                return text
            except BadRequestError as exc:
                if kwargs and attempt == 1:  # some providers/models reject JSON mode: retry plain, we parse anyway
                    kwargs = {}
                    continue
                errors.append(f"{c['provider']}: {exc}")
                break
            except Exception as exc:
                errors.append(f"{c['provider']}: {type(exc).__name__}: {str(exc)[:160]}")
                break
        log.warning("LLM provider %s failed, trying next", c["provider"])
    raise RuntimeError("All LLM providers failed: " + " | ".join(errors))


INTERPRET_SYSTEM = """You are the answer-interpretation module of a mental-health screening voice agent used in India.
Respondents answer in English, Hindi (Devanagari) or Hinglish (romanised, code-mixed). Text comes from speech-to-text and may contain errors.

Map the respondent's reply about ONE questionnaire item onto the standard frequency scale for the LAST 2 WEEKS:
0 = not at all, 1 = several days, 2 = more than half the days, 3 = nearly every day.

Rules:
- Score only what the reply says about this item.
- "sometimes / kabhi kabhi / kuch din / thoda" -> 1. "often / aksar / mostly / zyada tar" -> 2. "daily / roz / always / hamesha / har din" -> 3. Clear denial -> 0.
- If the reply gives no usable frequency, score = null.
- intent = "answer" if they answered, "question" if they asked something (e.g. what this means), otherwise "unclear".
- risk = true if the reply mentions suicidal thoughts, wanting to die, or self-harm, in any language, even indirectly. If unsure, true.
Return ONLY a JSON object: {"score": 0|1|2|3|null, "confidence": 0.0-1.0, "intent": "answer"|"question"|"unclear", "risk": true|false, "reason": "<10 words"}"""

ANSWER_SYSTEM = """You are a warm, careful assistant inside a mental-health SCREENING tool (not a diagnosis or therapy tool).
Answer the question using ONLY the numbered context passages, in at most 3 short sentences, simple words.
Reply in the SAME language and script as the question: Hindi in Devanagari, English, or Hinglish (Hindi in Roman script, e.g. "aapko 5 minute lagenge"). If unsure, use {lang_name}.
Cite the passages you used with their number in square brackets, e.g. [1] or [2].
This service is for people in INDIA. For any crisis, suicide or helpline question give ONLY Tele-MANAS 14416 / 1-800-891-4416
and emergency 112. NEVER give helpline or emergency numbers from other countries (e.g. 988, 911, US "Lifeline"), even if they appear in the context.
Never diagnose, never give medication advice. If the context does not cover the question, say so, say a doctor or counsellor can help, and mention Tele-MANAS 14416."""


def _chat(system: str, user: str, json_mode: bool, max_tokens: int = 300) -> str:
    return complete(CHAIN, [{"role": "system", "content": system}, {"role": "user", "content": user}], json_mode,
                    max_tokens=max_tokens)


def _parse_json(raw: str) -> dict | None:
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def interpret_with_llm(item: dict, text: str) -> dict | None:
    if not CHAIN:
        return None
    try:
        data = _parse_json(_chat(INTERPRET_SYSTEM, f"Item: {item['en']}\nReply: {text}", json_mode=True))
    except Exception as exc:
        log.warning("LLM interpret failed: %s", exc)
        return None
    if not data:
        return None
    score = data.get("score")
    if score is not None:
        try:
            score = int(score)
        except (TypeError, ValueError):
            score = None
        if score not in (0, 1, 2, 3):
            score = None
    try:
        conf = float(data.get("confidence", 0.0))
    except (TypeError, ValueError):
        conf = 0.0
    intent = data.get("intent") if data.get("intent") in ("answer", "question", "unclear") else "unclear"
    return {"score": score, "confidence": max(0.0, min(conf, 1.0)), "intent": intent,
            "risk": bool(data.get("risk")), "method": "llm"}


def interpret_with_rules(text: str) -> dict:
    # A question ("kuch din ka matlab kya hai?") must not be scored just because it quotes an option.
    if rules.is_question(text):
        return {"score": None, "confidence": 0.0, "intent": "question", "risk": False, "method": "rules"}
    score, conf = rules.score_answer(text)
    intent = "answer" if score is not None else "unclear"
    return {"score": score, "confidence": conf, "intent": intent, "risk": False, "method": "rules"}


def interpret(item: dict, text: str, use_llm: bool = True) -> dict:
    """Hybrid: LLM first, rules as fallback. Safety is always the union of both."""
    result = (interpret_with_llm(item, text) if use_llm else None) or interpret_with_rules(text)
    result["risk"] = result["risk"] or rules.detect_risk(text)
    return result


def grounded_answer(question: str, context: str, lang: str) -> str | None:
    if not CHAIN:
        return None
    try:
        system = ANSWER_SYSTEM.format(lang_name="Hindi (Devanagari script)" if lang == "hi" else "English")
        # Reasoning models (gpt-oss, Gemini 3) spend tokens thinking first: a low cap truncates the answer.
        return _chat(system, f"Context:\n{context}\n\nQuestion: {question}", json_mode=False, max_tokens=1200).strip() or None
    except Exception as exc:
        log.warning("LLM answer failed: %s", exc)
        return None
