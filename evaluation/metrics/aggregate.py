"""Combine retrieval and RAGAS scores for a run into one comparable summary.

The frozen harness produced two metric files with different shapes, and every table in
docs/RESULTS.md was assembled by hand from ad-hoc one-liners. That made the published
numbers unreproducible by anything in the repository. This module is the single source
those tables should come from.
"""

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
REPORTS = ROOT / "evaluation" / "reports"

RAGAS_METRICS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")

# Column order for every export. Retrieval first, then judged quality, then the two
# operational numbers — quality before cost, because cost is only meaningful once the
# quality is known.
COLUMNS = (
    ("recall_at_5", "Recall@5", "{:.3f}"),
    ("mrr", "MRR", "{:.3f}"),
    ("faithfulness", "Faithfulness", "{:.3f}"),
    ("answer_relevancy", "Answer relevancy", "{:.3f}"),
    ("context_precision", "Context precision", "{:.3f}"),
    ("context_recall", "Context recall", "{:.3f}"),
    ("latency_ms", "Latency (ms)", "{:.0f}"),
    ("cost_usd", "Cost / query", "{:.6f}"),
)


def common_questions(ragas: dict, pipelines: list[str], metric: str) -> list[str]:
    """Question ids where `metric` scored successfully in EVERY pipeline.

    The judge occasionally fails on one pipeline and not another — truncated structured
    output, usually on long reference answers. Averaging each pipeline over whatever it
    happened to score compares different question sets and calls it a difference. This
    is the set that makes the comparison honest.
    """
    if not pipelines:
        return []
    per_pipeline = [
        {q for q, s in ragas.get(p, {}).get("per_question", {}).items() if s.get(metric) is not None}
        for p in pipelines
    ]
    return sorted(set.intersection(*per_pipeline)) if per_pipeline else []


def build(run_dir: pathlib.Path) -> dict:
    runs = json.loads((run_dir / "runs.json").read_text(encoding="utf-8"))
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))

    retrieval_path = run_dir / "metrics_retrieval.json"
    ragas_path = run_dir / "metrics_ragas.json"
    retrieval = json.loads(retrieval_path.read_text(encoding="utf-8")) if retrieval_path.exists() else {}
    ragas = json.loads(ragas_path.read_text(encoding="utf-8")) if ragas_path.exists() else {}
    judge = ragas.pop("_judge", None) if ragas else None

    pipelines = [p for p in runs if p in retrieval or p in ragas]

    common = {m: common_questions(ragas, pipelines, m) for m in RAGAS_METRICS} if ragas else {}

    rows = {}
    for p in pipelines:
        r = retrieval.get(p, {})
        row = {
            "recall_at_5": r.get("mean_recall_at_5"),
            "mrr": r.get("mrr"),
            "latency_ms": r.get("mean_latency_ms"),
            "cost_usd": r.get("mean_cost_usd"),
            "total_cost_usd": r.get("total_cost_usd"),
            "questions_scored": r.get("questions_scored"),
        }
        per_q = ragas.get(p, {}).get("per_question", {})
        for m in RAGAS_METRICS:
            ids = common.get(m, [])
            vals = [per_q[q][m] for q in ids if per_q.get(q, {}).get(m) is not None]
            row[m] = sum(vals) / len(vals) if vals else None
            # Kept alongside so a reader can see whether the honest common-subset mean
            # differs from the all-questions one, instead of having to trust that it
            # does not.
            own = [s[m] for s in per_q.values() if s.get(m) is not None]
            row[f"{m}_all"] = sum(own) / len(own) if own else None
            row[f"{m}_n"] = len(vals)
        rows[p] = row

    return {
        "run_id": manifest["run_id"],
        "dataset": manifest.get("dataset"),
        "git_commit": manifest.get("git_commit"),
        "imported": manifest.get("imported", False),
        "pipelines": pipelines,
        "common_question_ids": common,
        "judge": judge,
        "rows": rows,
        "totals": manifest.get("totals"),
    }


def save(run_dir: pathlib.Path) -> dict:
    summary = build(run_dir)
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
