"""End-to-end RAG evaluation with DeepEval (LLM-as-judge), using a FREE judge model.

    uv run --group eval python -m eval.run_deepeval --limit 12

Metrics (no reference answers needed):
  * Faithfulness         - is every claim in the answer supported by the retrieved context? (hallucination check)
  * Answer relevancy     - does the answer address the question?
  * Contextual relevancy - how much of the retrieved context is relevant to the question? (retriever quality)

The judge is whatever OpenAI-compatible model app/config.py points to (Groq / Gemini free tier, or local Ollama),
wrapped as a DeepEval custom model, so no OpenAI key and no Confident AI account are needed.
Metrics run sequentially (async_mode=False) to stay inside free-tier rate limits.
Writes eval/report_deepeval.md and eval/results_deepeval.json.
"""
import argparse
import csv
import json
import os
import re
import sys
import time
from pathlib import Path

os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, llm, rag  # noqa: E402


def build_judge():
    from deepeval.models import DeepEvalBaseLLM

    class FreeTierJudge(DeepEvalBaseLLM):
        """Judge with its own fallback chain: Qwen on Groq -> Gemini -> OpenRouter (keys permitting).
        A different model family from the generator (gpt-oss) avoids self-preference bias."""

        def __init__(self):
            provider = os.getenv("JUDGE_PROVIDER", "groq").lower()
            model = os.getenv("JUDGE_MODEL", "qwen/qwen3.8-27b" if provider == "groq" else config.PROVIDERS[provider][2])
            fallbacks = [x.strip() for x in os.getenv("JUDGE_FALLBACKS", "gemini,openrouter").split(",") if x.strip()]
            self.chain = llm.build_chain(provider, model, fallbacks)
            if not self.chain:
                sys.exit("No judge provider has an API key. Add GROQ_API_KEY, GEMINI_API_KEY or OPENROUTER_API_KEY.")
            self.used: set[str] = set()

        def load_model(self):
            return self.chain

        def generate(self, prompt: str, schema=None):
            for attempt in range(3):
                try:
                    text = llm.complete(self.chain, [{"role": "user", "content": prompt}],
                                        json_mode=schema is not None, max_tokens=2000)
                    break
                except RuntimeError as exc:
                    if attempt == 2:
                        raise
                    print(f"  all judge providers busy, retrying in {10 * (attempt + 1)}s: {str(exc)[:120]}")
                    time.sleep(10 * (attempt + 1))
            self.used.add(f"{llm.last_used['provider']}:{llm.last_used['model']}")
            if schema is None:
                return text
            m = re.search(r"\{.*\}", text, re.S)
            return schema.model_validate_json(m.group(0) if m else text)

        async def a_generate(self, prompt: str, schema=None):
            return self.generate(prompt, schema)

        def get_model_name(self):
            return " -> ".join(f"{c['provider']}:{c['model']}" for c in self.chain)

    return FreeTierJudge()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=12, help="questions to evaluate (each costs several judge calls)")
    ap.add_argument("--threshold", type=float, default=0.7)
    args = ap.parse_args()
    if not llm.available():
        sys.exit("DeepEval needs a judge LLM. Add a free GROQ_API_KEY (or GEMINI_API_KEY / Ollama) to .env first.")

    from deepeval.metrics import AnswerRelevancyMetric, ContextualRelevancyMetric, FaithfulnessMetric
    from deepeval.test_case import LLMTestCase

    judge = build_judge()
    metrics = {
        "faithfulness": lambda: FaithfulnessMetric(model=judge, threshold=args.threshold, async_mode=False),
        "answer_relevancy": lambda: AnswerRelevancyMetric(model=judge, threshold=args.threshold, async_mode=False),
        "contextual_relevancy": lambda: ContextualRelevancyMetric(model=judge, threshold=0.5, async_mode=False),
    }
    rows = list(csv.DictReader(open(ROOT / "eval" / "rag_questions.csv", encoding="utf-8")))
    # Spread the sample across languages rather than taking the first N.
    rows = sorted(rows, key=lambda r: (int(r["id"]) % 3, int(r["id"])))[: args.limit]

    records = []
    for r in rows:
        lang = "hi" if r["language"] == "hi" else "en"
        out = rag.answer(r["question"], lang)
        tc = LLMTestCase(input=r["question"], actual_output=out["answer"], retrieval_context=out["contexts"])
        rec = {"id": r["id"], "language": r["language"], "question": r["question"], "answer": out["answer"]}
        for name, make in metrics.items():
            m = make()
            try:
                m.measure(tc)
                rec[name] = round(m.score, 3)
                rec[name + "_reason"] = m.reason
            except Exception as exc:
                rec[name] = None
                rec[name + "_reason"] = f"error: {exc}"
        records.append(rec)
        print(f"[{r['id']}] " + "  ".join(f"{n}={rec[n]}" for n in metrics))

    summary = {}
    for name in metrics:
        vals = [x[name] for x in records if x[name] is not None]
        thr = 0.5 if name == "contextual_relevancy" else args.threshold
        summary[name] = {"mean": round(sum(vals) / len(vals), 3) if vals else None,
                         "pass_rate": round(sum(v >= thr for v in vals) / len(vals), 3) if vals else None,
                         "threshold": thr, "n": len(vals)}

    out = {"judge": ", ".join(sorted(judge.used)) or judge.get_model_name(), "generator": ", ".join(llm.chain_info()[:1]),
           "summary": summary, "records": records}
    (ROOT / "eval" / "results_deepeval.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    md = ["# DeepEval: RAG answer quality", "", f"Generator: `{out['generator']}` · Judge: `{out['judge']}` · "
          f"{len(records)} questions", "", "| Metric | Mean | Pass rate | Threshold |", "|---|---|---|---|"]
    md += [f"| {k} | {v['mean']} | {v['pass_rate']} | {v['threshold']} |" for k, v in summary.items()]
    md += ["", "| id | lang | question | faithfulness | answer rel. | context rel. |", "|---|---|---|---|---|---|"]
    md += [f"| {x['id']} | {x['language']} | {x['question']} | {x['faithfulness']} | {x['answer_relevancy']} | "
           f"{x['contextual_relevancy']} |" for x in records]
    gen_models = {m.split(":", 1)[1] for m in llm.chain_info()[:1]}
    same = any(u.split(":", 1)[1] in gen_models for u in judge.used)
    md += ["", ("Warning: generator and judge are the SAME model, so scores may be inflated by self-preference bias. "
                "Set JUDGE_MODEL to a different model family.") if same else
           "Generator and judge are different model families, which reduces self-preference bias."]
    (ROOT / "eval" / "report_deepeval.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:8]))


if __name__ == "__main__":
    main()
