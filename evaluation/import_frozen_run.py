"""Import the frozen eval/runs.json into the versioned run layout.

The published four-pipeline comparison cost real money and cannot be re-run for free.
This lifts it into `evaluation/reports/` so the new metrics and report code can be
validated against the exact data that produced `docs/RESULTS.md`, without paying twice
and without touching `eval/`.

The manifest is marked `imported` and carries no git commit of its own: these results
predate this framework, and claiming otherwise would be a false provenance record.

    python -m evaluation.import_frozen_run
"""

import hashlib
import json
import pathlib

from evaluation.runners import registry

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "eval" / "runs.json"
RUN_ID = "imported__benchmark_v1__eval-frozen"
RUN_DIR = ROOT / "evaluation" / "reports" / RUN_ID


def main() -> None:
    reg = registry.load()
    runs = json.loads(SOURCE.read_text(encoding="utf-8"))

    # Add the chunk_id view the frozen runner never recorded. Line numbers stay so the
    # imported file remains diffable against its source.
    unmapped = 0
    for per_question in runs.values():
        for run in per_question.values():
            if "error" in run:
                continue
            chunks = []
            for ln in run["retrieved_lines"]:
                cid = reg["by_line_from"].get(ln)
                if cid is None and ln is not None:
                    unmapped += 1
                chunks.append(cid)
            run["retrieved_chunks"] = chunks

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "runs.json").write_text(
        json.dumps(runs, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (RUN_DIR / "manifest.json").write_text(
        json.dumps(
            {
                "run_id": RUN_ID,
                "imported": True,
                "source": "eval/runs.json",
                "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                "dataset": "benchmark_v1",
                "chunk_registry_sha256": reg["content_sha256"],
                "git_commit": None,
                "note": (
                    "The published four-pipeline comparison, produced by the frozen "
                    "eval/ harness before this framework existed. Imported so metrics "
                    "and reports can be validated against real data without re-running "
                    "it. Latency and cost are as originally measured."
                ),
                "known_defect": (
                    "metrics_ragas.json['_judge'] holds only the LAST scoring session "
                    "(the Cohere pipeline: 130 calls, US$0.0321). The frozen scorer "
                    "overwrote the field instead of accumulating across sessions, so "
                    "the true judge total for all four pipelines is US$0.1281 across "
                    "520 calls, as reported in docs/RESULTS.md. Any judge figure read "
                    "out of this imported run understates the total."
                ),
                "pipelines": sorted(runs),
                "totals": {
                    name: {
                        "ok": sum(1 for r in per_q.values() if "error" not in r),
                        "failed": sum(1 for r in per_q.values() if "error" in r),
                        "cost_usd": round(
                            sum(r["cost_usd"] for r in per_q.values() if "error" not in r), 6
                        ),
                    }
                    for name, per_q in runs.items()
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # Carry the frozen RAGAS scores across too. They cost US$0.128 of judge tokens and
    # re-running them would neither be free nor give the same numbers, since generation
    # at temperature 0 is not bit-reproducible.
    frozen_ragas = ROOT / "eval" / "metrics_ragas.json"
    if frozen_ragas.exists():
        (RUN_DIR / "metrics_ragas.json").write_text(
            frozen_ragas.read_text(encoding="utf-8"), encoding="utf-8"
        )

    print(f"imported {len(runs)} pipelines -> {RUN_DIR}")
    if unmapped:
        print(f"WARNING: {unmapped} retrieved lines had no chunk in the registry")


if __name__ == "__main__":
    main()
