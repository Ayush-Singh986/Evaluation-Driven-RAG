"""Retrieval metrics: Recall@5 and MRR. No LLM involved, so these are exact and free.

Both are scored against the hand-built relevance judgements in ground_truth.json,
joined on the chunk's starting line number.
"""

import json
import pathlib

HERE = pathlib.Path(__file__).parent
K = 5


def recall_at_k(retrieved, relevant, k=K):
    """Fraction of the relevant chunks that appear in the top k.

    Note this is recall over the whole relevant set, not recall@k capped at 1.0 when
    there are more than k relevant chunks. Q9 has 8 relevant chunks and only 5 slots,
    so its ceiling is 5/8 = 0.625 by construction — the number is comparable ACROSS
    pipelines but not across questions.
    """
    if not relevant:
        return None
    hits = len(set(retrieved[:k]) & set(relevant))
    return hits / len(relevant)


def reciprocal_rank(retrieved, relevant):
    """1 / rank of the first relevant chunk; 0 if none was retrieved."""
    for i, line in enumerate(retrieved, start=1):
        if line in relevant:
            return 1.0 / i
    return 0.0


def main():
    gt = json.loads((HERE / "ground_truth.json").read_text(encoding="utf-8"))
    runs = json.loads((HERE / "runs.json").read_text(encoding="utf-8"))
    relevance = {q["id"]: q["relevant_lines"] for q in gt["questions"]}

    results = {}
    for pipeline, per_question in runs.items():
        rows = {}
        for qid, run in per_question.items():
            if "error" in run:
                continue
            retrieved = [ln for ln in run["retrieved_lines"] if ln is not None]
            rel = relevance[qid]
            rows[qid] = {
                "recall_at_5": recall_at_k(retrieved, rel),
                "reciprocal_rank": reciprocal_rank(retrieved, rel),
                "hits": sorted(set(retrieved[:K]) & set(rel)),
                "relevant_total": len(rel),
                "latency_ms": run["latency_ms"],
                "cost_usd": run["cost_usd"],
            }
        n = len(rows) or 1
        results[pipeline] = {
            "per_question": rows,
            "mean_recall_at_5": sum(r["recall_at_5"] for r in rows.values()) / n,
            "mrr": sum(r["reciprocal_rank"] for r in rows.values()) / n,
            "mean_latency_ms": sum(r["latency_ms"] for r in rows.values()) / n,
            "mean_cost_usd": sum(r["cost_usd"] for r in rows.values()) / n,
            "questions_scored": len(rows),
        }

    out = HERE / "metrics_retrieval.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print(f"{'pipeline':<16}{'Recall@5':>10}{'MRR':>8}{'latency':>11}{'cost/query':>13}")
    for name, r in results.items():
        print(
            f"{name:<16}{r['mean_recall_at_5']:>10.3f}{r['mrr']:>8.3f}"
            f"{r['mean_latency_ms']:>9.0f}ms{r['mean_cost_usd']:>13.6f}"
        )
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
