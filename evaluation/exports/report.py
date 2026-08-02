"""Render a run summary as JSON, CSV and Markdown.

    python -m evaluation.exports.report <run_id>
    python -m evaluation.exports.report --latest

The Markdown table is meant to be pasted into docs/RESULTS.md, so the numbers there
come from a command rather than from someone retyping them.
"""

import argparse
import csv
import json
import pathlib
import sys

from evaluation.metrics import aggregate

REPORTS = pathlib.Path(__file__).resolve().parents[2] / "evaluation" / "reports"

# Metrics where a higher value is better. Cost and latency are not.
HIGHER_IS_BETTER = {
    "recall_at_5", "mrr", "faithfulness", "answer_relevancy",
    "context_precision", "context_recall",
}

LABELS = {
    "naive": "Naive",
    "hybrid": "Hybrid",
    "rerank_llm": "+ GPT-4o-mini rerank",
    "rerank_cohere": "+ Cohere rerank",
}


def resolve(run_id: str | None, latest: bool) -> pathlib.Path:
    if latest:
        candidates = sorted(d for d in REPORTS.iterdir() if (d / "runs.json").exists())
        if not candidates:
            sys.exit(f"no runs in {REPORTS}")
        return candidates[-1]
    if not run_id:
        sys.exit("give a run_id or --latest")
    path = REPORTS / run_id
    if not path.exists():
        sys.exit(f"no run at {path}")
    return path


def best(rows: dict, pipelines: list[str], key: str):
    # Nothing wins a one-horse race: highlighting every cell of a single-pipeline run
    # reads as a comparison that was never made.
    if len(pipelines) < 2:
        return None
    values = [(p, rows[p].get(key)) for p in pipelines if rows[p].get(key) is not None]
    if not values:
        return None
    pick = max if key in HIGHER_IS_BETTER else min
    return pick(values, key=lambda kv: kv[1])[0]


def write_csv(summary: dict, path: pathlib.Path) -> None:
    pipelines = summary["pipelines"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["metric"] + pipelines)
        for key, label, _fmt in aggregate.COLUMNS:
            w.writerow([label] + [summary["rows"][p].get(key, "") for p in pipelines])
        # Sample size per RAGAS metric belongs in the export: a mean over 8 questions
        # and a mean over 10 are not the same measurement.
        for m in aggregate.RAGAS_METRICS:
            w.writerow([f"{m} (n)"] + [summary["rows"][p].get(f"{m}_n", "") for p in pipelines])


def write_markdown(summary: dict, path: pathlib.Path) -> None:
    pipelines = summary["pipelines"]
    names = [LABELS.get(p, p) for p in pipelines]
    lines = [
        f"# {summary['run_id']}",
        "",
        f"Dataset `{summary['dataset']}`"
        + (f", commit `{summary['git_commit']}`" if summary.get("git_commit") else "")
        + ("  ·  **imported run**" if summary.get("imported") else ""),
        "",
        "| Metric | " + " | ".join(names) + " |",
        "| --- | " + " | ".join("---" for _ in names) + " |",
    ]

    for key, label, fmt in aggregate.COLUMNS:
        winner = best(summary["rows"], pipelines, key)
        cells = []
        for p in pipelines:
            v = summary["rows"][p].get(key)
            if v is None:
                cells.append("—")
                continue
            text = fmt.format(v)
            if key == "cost_usd":
                text = f"US${text}"
            cells.append(f"**{text}**" if p == winner else text)
        lines.append(f"| {label} | " + " | ".join(cells) + " |")

    lines.append("")
    counts = {m: len(summary["common_question_ids"].get(m, [])) for m in aggregate.RAGAS_METRICS}
    if counts and any(counts.values()):
        uniform = len(set(counts.values())) == 1
        if uniform:
            lines.append(
                f"RAGAS metrics are averaged over the {next(iter(counts.values()))} questions "
                "scored successfully in every pipeline."
            )
        else:
            lines.append("RAGAS metrics are averaged over the questions scored in every pipeline: "
                         + ", ".join(f"{m} {n}" for m, n in counts.items()) + ".")
    if summary.get("judge"):
        j = summary["judge"]
        lines.append(
            f"\nJudge `{j.get('model')}`: {j.get('api_calls')} calls, "
            f"{j.get('prompt_tokens'):,} prompt + {j.get('completion_tokens'):,} completion tokens, "
            f"US${j.get('cost_usd'):.4f}."
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="Export a run summary.")
    ap.add_argument("run_id", nargs="?")
    ap.add_argument("--latest", action="store_true")
    args = ap.parse_args()

    run_dir = resolve(args.run_id, args.latest)
    summary = aggregate.save(run_dir)
    write_csv(summary, run_dir / "summary.csv")
    write_markdown(summary, run_dir / "summary.md")

    print(f"{run_dir.name}")
    for name in ("summary.json", "summary.csv", "summary.md"):
        print(f"  {name}")
    print()
    print((run_dir / "summary.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
