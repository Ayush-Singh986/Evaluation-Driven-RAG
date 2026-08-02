"""Pin every published number against what the new framework computes.

The thirty-two values below are transcribed from the four-pipeline table in
docs/RESULTS.md. This asserts that running the new dataset, labels, registry, metrics
and aggregator over the frozen runs reproduces all of them.

It is the regression test for the whole migration: if a refactor changes what a metric
means, or the chunk registry drifts, or the common-subset logic breaks, this fails.

    python -m evaluation.test_published_parity
"""

import json
import pathlib
import sys

from evaluation.metrics import aggregate

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUN_DIR = ROOT / "evaluation" / "reports" / "imported__benchmark_v1__eval-frozen"

# From docs/RESULTS.md, "Full comparison — 10 questions, 4 pipelines".
# Faithfulness is the common-subset (n=8) figure the table reports.
PUBLISHED = {
    "naive":         {"recall_at_5": 0.430, "mrr": 0.817, "faithfulness": 0.806,
                      "answer_relevancy": 0.823, "context_precision": 0.884,
                      "context_recall": 0.870, "latency_ms": 3676, "cost_usd": 0.000250},
    "hybrid":        {"recall_at_5": 0.488, "mrr": 0.800, "faithfulness": 0.886,
                      "answer_relevancy": 0.814, "context_precision": 0.968,
                      "context_recall": 0.980, "latency_ms": 3324, "cost_usd": 0.000269},
    "rerank_llm":    {"recall_at_5": 0.704, "mrr": 1.000, "faithfulness": 0.946,
                      "answer_relevancy": 0.821, "context_precision": 0.936,
                      "context_recall": 0.935, "latency_ms": 6496, "cost_usd": 0.000930},
    "rerank_cohere": {"recall_at_5": 0.615, "mrr": 0.950, "faithfulness": 0.919,
                      "answer_relevancy": 0.825, "context_precision": 0.989,
                      "context_recall": 1.000, "latency_ms": 5286, "cost_usd": 0.002272},
}

# The published table is rounded to 3 decimals (latency to whole ms, cost to 6). Compare
# at the precision that was actually published — a tighter tolerance would be asserting
# something the document never claimed.
TOLERANCE = {"latency_ms": 0.5, "cost_usd": 5e-7}
DEFAULT_TOLERANCE = 5e-4


def main() -> None:
    if not (RUN_DIR / "runs.json").exists():
        sys.exit("imported run missing. Run: python -m evaluation.import_frozen_run")
    if not (RUN_DIR / "metrics_retrieval.json").exists():
        sys.exit(f"scores missing. Run: python -m evaluation.metrics.retrieval {RUN_DIR.name}")

    summary = aggregate.build(RUN_DIR)
    failures, checked = [], 0

    for pipeline, expected in PUBLISHED.items():
        row = summary["rows"].get(pipeline)
        if row is None:
            failures.append(f"{pipeline}: missing from summary")
            continue
        for metric, want in expected.items():
            got = row.get(metric)
            checked += 1
            if got is None:
                failures.append(f"{pipeline}.{metric}: not computed")
                continue
            tol = TOLERANCE.get(metric, DEFAULT_TOLERANCE)
            if abs(got - want) > tol:
                failures.append(
                    f"{pipeline}.{metric}: published {want} but computed {got:.6f} "
                    f"(tolerance {tol})"
                )

    # The faithfulness common subset is itself part of the published claim.
    n = len(summary["common_question_ids"].get("faithfulness", []))
    checked += 1
    if n != 8:
        failures.append(f"faithfulness common subset is {n} questions, published says 8")

    print(f"checked {checked} published values across {len(PUBLISHED)} pipelines")
    if failures:
        print()
        for f in failures:
            print(f"FAIL {f}")
        sys.exit(1)
    print("PASS — the framework reproduces every published number")


if __name__ == "__main__":
    main()
