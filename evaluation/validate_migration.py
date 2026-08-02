"""Prove the migrated benchmark reproduces the published numbers exactly.

Recomputes Recall@5 and MRR from the NEW dataset and labels against the frozen
eval/runs.json, and compares against eval/metrics_retrieval.json — the file the
published tables in docs/RESULTS.md were read from.

Any difference means the migration changed the meaning of the benchmark, which is the
one thing it must not do. Exits non-zero on mismatch so it can gate a commit.

    python -m evaluation.validate_migration
"""

import json
import pathlib
import sys

from evaluation.runners import registry

ROOT = pathlib.Path(__file__).resolve().parents[1]
K = 5


def recall_at_k(retrieved, relevant, k=K):
    if not relevant:
        return None
    return len(set(retrieved[:k]) & set(relevant)) / len(relevant)


def reciprocal_rank(retrieved, relevant):
    for i, item in enumerate(retrieved, start=1):
        if item in relevant:
            return 1.0 / i
    return 0.0


def main() -> None:
    reg = registry.load()
    labels = json.loads(
        (ROOT / "evaluation" / "ground_truth" / "relevance_labels.json").read_text(
            encoding="utf-8"
        )
    )["labels"]
    runs = json.loads((ROOT / "eval" / "runs.json").read_text(encoding="utf-8"))
    published = json.loads(
        (ROOT / "eval" / "metrics_retrieval.json").read_text(encoding="utf-8")
    )

    failures = []
    for pipeline, per_question in runs.items():
        rows = {}
        for qid, run in per_question.items():
            if "error" in run:
                continue
            # Same translation the new runner will do: line number -> chunk id.
            retrieved = [
                reg["by_line_from"][ln]
                for ln in run["retrieved_lines"]
                if ln is not None and ln in reg["by_line_from"]
            ]
            relevant = labels[qid]["relevant_chunks"]
            rows[qid] = (recall_at_k(retrieved, relevant), reciprocal_rank(retrieved, relevant))

        n = len(rows) or 1
        got = {
            "mean_recall_at_5": sum(r for r, _ in rows.values()) / n,
            "mrr": sum(m for _, m in rows.values()) / n,
        }
        for metric, value in got.items():
            expected = published[pipeline][metric]
            # Exact equality, not a tolerance: both sides are the same arithmetic over
            # the same runs. A float difference here would mean the label sets differ.
            status = "ok" if value == expected else "MISMATCH"
            if status != "ok":
                failures.append((pipeline, metric, expected, value))
            print(f"{pipeline:<16}{metric:<18}published={expected:.6f} recomputed={value:.6f}  {status}")

    print()
    if failures:
        for pipeline, metric, exp, got_v in failures:
            print(f"FAIL {pipeline}.{metric}: published {exp} != recomputed {got_v}")
        sys.exit(1)
    print("migration validated: benchmark_v1 reproduces the published retrieval metrics exactly")


if __name__ == "__main__":
    main()
