"""Retrieval evaluation (no LLM, free, deterministic): compares sparse vs dense vs hybrid search.

    uv run python -m eval.run_retrieval_eval

Metrics per mode, overall and per language: Hit@1, Hit@3, Hit@5, MRR@5.
A hit = a retrieved chunk from the expected file whose section heading starts with the expected section.
Writes eval/report_retrieval.md and eval/results_retrieval.json.
"""
import csv
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import rag  # noqa: E402

MODES = ["sparse", "dense", "hybrid"]
K = 5


def rank_of(hits: list[dict], source: str, section: str) -> int | None:
    for i, h in enumerate(hits, 1):
        if h["source"] == source and h["section"].lower().startswith(section.lower()):
            return i
    return None


def main() -> None:
    rows = list(csv.DictReader(open(ROOT / "eval" / "rag_questions.csv", encoding="utf-8")))
    kb = rag.kb()
    results, misses = {}, defaultdict(list)
    for mode in MODES:
        per = defaultdict(lambda: {"n": 0, "h1": 0, "h3": 0, "h5": 0, "rr": 0.0})
        t0 = time.perf_counter()
        for r in rows:
            hits = kb.search(r["question"], k=K, mode=mode)
            rank = rank_of(hits, r["expected_source"], r["expected_section"])
            for key in ("all", r["language"]):
                s = per[key]
                s["n"] += 1
                s["h1"] += rank == 1
                s["h3"] += rank is not None and rank <= 3
                s["h5"] += rank is not None
                s["rr"] += 1 / rank if rank else 0
            if rank != 1:
                misses[mode].append({"id": r["id"], "question": r["question"], "expected": r["expected_section"],
                                     "rank": rank, "top1": hits[0]["section"] if hits else None})
        ms = (time.perf_counter() - t0) / len(rows) * 1000
        results[mode] = {k: {"n": v["n"], "hit@1": round(v["h1"] / v["n"], 3), "hit@3": round(v["h3"] / v["n"], 3),
                             "hit@5": round(v["h5"] / v["n"], 3), "mrr@5": round(v["rr"] / v["n"], 3)}
                         for k, v in per.items()}
        results[mode]["latency_ms"] = round(ms, 1)

    out = {"n_questions": len(rows), "embed_model": rag.config.EMBED_MODEL, "results": results, "misses": misses}
    (ROOT / "eval" / "results_retrieval.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    md = ["# Retrieval evaluation", "", f"{len(rows)} questions (en / hi / hinglish), knowledge base on Qdrant, "
          f"dense model `{rag.config.EMBED_MODEL}`.", "",
          "| Mode | Hit@1 | Hit@3 | Hit@5 | MRR@5 | Latency (ms/query) |", "|---|---|---|---|---|---|"]
    for m in MODES:
        a = results[m]["all"]
        md.append(f"| {m} | {a['hit@1']} | {a['hit@3']} | {a['hit@5']} | {a['mrr@5']} | {results[m]['latency_ms']} |")
    langs = sorted(k for k in results["hybrid"] if k not in ("all", "latency_ms"))
    md += ["", "Hit@1 by language:", "", "| Mode | " + " | ".join(langs) + " |", "|---" * (len(langs) + 1) + "|"]
    for m in MODES:
        md.append(f"| {m} | " + " | ".join(str(results[m][lang]["hit@1"]) for lang in langs) + " |")
    md += ["", "## Hybrid misses (not ranked first)", "", "| id | question | expected | rank | got |", "|---|---|---|---|---|"]
    md += [f"| {x['id']} | {x['question']} | {x['expected']} | {x['rank']} | {x['top1']} |" for x in misses["hybrid"]]
    (ROOT / "eval" / "report_retrieval.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
