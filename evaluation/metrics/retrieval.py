"""Retrieval metrics. Deterministic, no LLM, free to recompute.

Scored against the hand-marked relevance labels, joined on chunk id.
"""

import argparse
import json
import pathlib
import sys

from evaluation.labels import labels_for

ROOT = pathlib.Path(__file__).resolve().parents[2]
REPORTS = ROOT / "evaluation" / "reports"
K = 5


def recall_at_k(retrieved, relevant, k=K):
    """Fraction of the relevant chunks that appear in the top k.

    Recall over the WHOLE relevant set, not capped at 1.0 when there are more than k
    relevant chunks. Q9 has 8 relevant chunks and 5 slots, so its ceiling is 0.625 by
    construction — the number compares pipelines, never questions.
    """
    if not relevant:
        return None
    return len(set(retrieved[:k]) & set(relevant)) / len(relevant)


def reciprocal_rank(retrieved, relevant):
    """1 / rank of the first relevant chunk; 0 if none was retrieved."""
    for i, chunk in enumerate(retrieved, start=1):
        if chunk in relevant:
            return 1.0 / i
    return 0.0


def load_labels(dataset: str) -> dict:
    """Labels for a dataset. The dataset must be explicit: scoring v2 against v1
    labels is exactly the mistake this resolves, so there is no default."""
    _, labels = labels_for(dataset)
    return labels


def score(runs: dict, labels: dict) -> dict:
    """Score every pipeline in a run. Returns per-question rows plus aggregates."""
    results = {}
    for pipeline, per_question in runs.items():
        rows = {}
        for qid, run in per_question.items():
            if "error" in run:
                continue
            retrieved = [c for c in run.get("retrieved_chunks", []) if c]
            relevant = labels[qid]["relevant_chunks"]
            rows[qid] = {
                "recall_at_5": recall_at_k(retrieved, relevant),
                "reciprocal_rank": reciprocal_rank(retrieved, relevant),
                "hits": sorted(set(retrieved[:K]) & set(relevant)),
                "relevant_total": len(relevant),
                "latency_ms": run["latency_ms"],
                "cost_usd": run["cost_usd"],
            }
        n = len(rows) or 1
        # Questions with an empty relevant set (the `negative` category, by design)
        # have no defined Recall@5: there is nothing to retrieve. None is kept in the
        # per-question rows and excluded here — including it as 0 would silently claim
        # the pipelines failed at something the question says cannot succeed. MRR is
        # well-defined there (no match ever -> 0.0) and stays in its own mean.
        recalls = [r["recall_at_5"] for r in rows.values() if r["recall_at_5"] is not None]
        results[pipeline] = {
            "per_question": rows,
            "questions_scored": len(rows),
            "recall_scored": len(recalls),
            "mean_recall_at_5": sum(recalls) / len(recalls) if recalls else None,
            "mrr": sum(r["reciprocal_rank"] for r in rows.values()) / n,
            "mean_latency_ms": sum(r["latency_ms"] for r in rows.values()) / n,
            "mean_cost_usd": sum(r["cost_usd"] for r in rows.values()) / n,
            "total_cost_usd": sum(r["cost_usd"] for r in rows.values()),
        }
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description="Score retrieval metrics for a run.")
    ap.add_argument("run_id")
    args = ap.parse_args()

    run_dir = REPORTS / args.run_id
    if not (run_dir / "runs.json").exists():
        sys.exit(f"no runs.json at {run_dir}")

    runs = json.loads((run_dir / "runs.json").read_text(encoding="utf-8"))
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    dataset = manifest.get("dataset")
    if not dataset:
        sys.exit(f"{args.run_id}: manifest has no dataset — cannot resolve its labels")
    results = score(runs, load_labels(dataset))
    (run_dir / "metrics_retrieval.json").write_text(
        json.dumps(results, indent=2), encoding="utf-8"
    )

    print(f"{'pipeline':<16}{'Recall@5':>10}{'MRR':>8}{'latency':>11}{'cost/query':>13}")
    for name, r in results.items():
        print(
            f"{name:<16}{r['mean_recall_at_5']:>10.3f}{r['mrr']:>8.3f}"
            f"{r['mean_latency_ms']:>9.0f}ms{r['mean_cost_usd']:>13.6f}"
        )


if __name__ == "__main__":
    main()
