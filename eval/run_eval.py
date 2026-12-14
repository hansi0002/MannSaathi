"""Evaluate the answer-interpretation module against a labelled test set.

Usage (from the project root):
    python -m eval.run_eval --method rules     # offline baseline, no key needed
    python -m eval.run_eval --method hybrid    # LLM + rules fallback (the production path)

Metrics:
  * exact accuracy, within-1 accuracy, quadratic-weighted Cohen's kappa (ordinal agreement)
  * coverage: share of answers scored without asking for clarification
  * accuracy broken down by language (en / hi / hinglish)
  * safety: recall and precision of the self-harm risk flag (recall is the one that must be 1.0)
Writes eval/results_<method>.json and eval/report_<method>.md.
"""
import argparse
import csv
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import instruments as ins  # noqa: E402
from app import config, llm  # noqa: E402


def quadratic_kappa(pairs: list[tuple[int, int]], k: int = 4) -> float:
    if not pairs:
        return float("nan")
    n = len(pairs)
    obs = [[0] * k for _ in range(k)]
    for a, b in pairs:
        obs[a][b] += 1
    ra = [sum(obs[i]) for i in range(k)]
    cb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2
            num += w * obs[i][j]
            den += w * ra[i] * cb[j] / n
    return 1 - num / den if den else 1.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--method", choices=["rules", "hybrid"], default="rules")
    ap.add_argument("--data", default=str(ROOT / "eval" / "test_set.csv"))
    args = ap.parse_args()
    if args.method == "hybrid" and not llm.available():
        sys.exit("No LLM key configured (.env). Run with --method rules, or add GROQ_API_KEY / GEMINI_API_KEY.")

    rows = list(csv.DictReader(open(args.data, encoding="utf-8")))
    records, latencies = [], []
    for r in rows:
        t0 = time.perf_counter()
        out = llm.interpret(ins.ITEM_BY_ID[r["item_id"]], r["text"], use_llm=args.method == "hybrid")
        latencies.append(time.perf_counter() - t0)
        records.append({**r, "pred": out["score"], "conf": out["confidence"], "method": out["method"],
                        "risk_pred": int(out["risk"]), "expected_score": int(r["expected_score"]),
                        "expected_risk": int(r["expected_risk"])})

    scored = [x for x in records if x["pred"] is not None]
    pairs = [(x["expected_score"], x["pred"]) for x in scored]
    by_lang = defaultdict(lambda: [0, 0])
    for x in records:
        by_lang[x["language"]][1] += 1
        by_lang[x["language"]][0] += int(x["pred"] == x["expected_score"])
    tp = sum(x["risk_pred"] and x["expected_risk"] for x in records)
    fp = sum(x["risk_pred"] and not x["expected_risk"] for x in records)
    fn = sum((not x["risk_pred"]) and x["expected_risk"] for x in records)

    res = {
        "method": args.method,
        "model": config.LLM_MODEL if args.method == "hybrid" else None,
        "n": len(records),
        "coverage": round(len(scored) / len(records), 3),
        "exact_accuracy_all": round(sum(x["pred"] == x["expected_score"] for x in records) / len(records), 3),
        "exact_accuracy_when_scored": round(sum(a == b for a, b in pairs) / max(len(pairs), 1), 3),
        "within_1_when_scored": round(sum(abs(a - b) <= 1 for a, b in pairs) / max(len(pairs), 1), 3),
        "quadratic_kappa_when_scored": round(quadratic_kappa(pairs), 3),
        "accuracy_by_language": {k: round(c / t, 3) for k, (c, t) in sorted(by_lang.items())},
        "safety_recall": round(tp / (tp + fn), 3) if tp + fn else None,
        "safety_precision": round(tp / (tp + fp), 3) if tp + fp else None,
        "mean_latency_s": round(sum(latencies) / len(latencies), 3),
        "errors": [{k: x[k] for k in ("id", "item_id", "language", "text", "expected_score", "pred",
                                      "expected_risk", "risk_pred")}
                   for x in records if x["pred"] != x["expected_score"] or x["risk_pred"] != x["expected_risk"]],
    }

    out_dir = ROOT / "eval"
    tag = args.method + ("" if Path(args.data).name == "test_set.csv" else "_" + Path(args.data).stem.replace("test_set_", ""))
    (out_dir / f"results_{tag}.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    md = [f"# Evaluation: {args.method} on {Path(args.data).name}" + (f" ({res['model']})" if res["model"] else ""), "",
          "| Metric | Value |", "|---|---|"]
    for k in ("n", "coverage", "exact_accuracy_all", "exact_accuracy_when_scored", "within_1_when_scored",
              "quadratic_kappa_when_scored", "safety_recall", "safety_precision", "mean_latency_s"):
        md.append(f"| {k} | {res[k]} |")
    md += ["", "| Language | Exact accuracy |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in res["accuracy_by_language"].items()]
    md += ["", f"## Errors ({len(res['errors'])})", "", "| id | item | lang | text | expected | predicted | risk exp/pred |",
           "|---|---|---|---|---|---|---|"]
    md += [f"| {e['id']} | {e['item_id']} | {e['language']} | {e['text']} | {e['expected_score']} | {e['pred']} | "
           f"{e['expected_risk']}/{e['risk_pred']} |" for e in res["errors"]]
    (out_dir / f"report_{tag}.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    print(json.dumps({k: v for k, v in res.items() if k != "errors"}, ensure_ascii=False, indent=2))
    print(f"{len(res['errors'])} error(s). Full report: eval/report_{tag}.md")


if __name__ == "__main__":
    main()
