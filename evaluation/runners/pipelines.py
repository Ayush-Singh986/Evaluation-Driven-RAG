"""Run a dataset through one or more pipelines into a versioned run directory.

Every execution gets its own `run_id` and its own directory under
`evaluation/reports/`. Nothing is ever overwritten, and a manifest records what
produced the numbers: which dataset, which label set, which corpus fingerprint, which
git commit. The frozen harness kept one `runs.json` and updated it in place, so a
partial failure silently left results from two different runs in one file — which is
exactly what happened when Cohere hit its rate limit mid-set.

    python -m evaluation.runners.pipelines --dataset benchmark_v1
    python -m evaluation.runners.pipelines --dataset benchmark_v1 --pipelines naive,hybrid
    python -m evaluation.runners.pipelines --dataset benchmark_extended_v2 --difficulty easy
    python -m evaluation.runners.pipelines --resume 20260802T1530__benchmark_v1__9ea2afc

An interrupted run resumes in place: `--resume <run_id>` refills only the pairs that
are missing or errored, never re-calling the ones already completed. A run killed
before its final write has no manifest.json; resume rebuilds it from the directory
name and runs.json instead of failing. Console output goes through a worker thread so
a stalled stdout pipe can never freeze the harness mid-question — that is what
silently killed the extended_v2 run at rerank-cohere Q75 on 2026-08-02, after n8n had
already answered.
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import pathlib
import queue
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from evaluation.labels import labels_for
from evaluation.runners import registry

ROOT = pathlib.Path(__file__).resolve().parents[2]
REPORTS = ROOT / "evaluation" / "reports"
DATASETS = ROOT / "evaluation" / "datasets"
BASE = "http://127.0.0.1:5681/webhook"
DUMP_URL = f"{BASE}/dump-chunks"

PIPELINES = {
    "naive": f"{BASE}/query-naive",
    "hybrid": f"{BASE}/query-hybrid",
    "rerank_llm": f"{BASE}/query-rerank-llm",
    "rerank_cohere": f"{BASE}/query-rerank-cohere",
}

# Seconds between questions, per pipeline. A Cohere trial key allows 10 API calls per
# minute. The pause sits between calls, never inside the measured window, so latency
# stays comparable with the unthrottled pipelines.
THROTTLE_S = {"rerank_cohere": 8.0}

# Retries per question. Rate limits and cold starts are transient; a wrong answer is
# not, and is never retried away.
MAX_ATTEMPTS = 3
RETRY_BACKOFF_S = 20.0

# Typical latency is 1.7-4.6 s; 90 s is generous headroom while keeping the cost of a
# dead webhook low: 3 attempts x 90 s + backoffs ~ 5 minutes worst case.
HTTP_TIMEOUT_S = 90

# Everything a flaky webhook can throw. OSError covers connection resets and dropped
# responses (RemoteDisconnected, BadStatusLine); JSONDecodeError covers a webhook that
# answers with something that is not JSON.
RETRYABLE = (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError)


class Console:
    """Progress output that can never block the run.

    A stalled stdout pipe (an IDE output panel, a redirect nobody drains) fills its
    64 KB buffer and blocks a plain print() forever. On 2026-08-02 that froze the
    runner right after n8n had answered rerank-cohere Q75: the response was received,
    no timeout fired (so no retry, no second n8n execution), and nothing was persisted
    because the print sat between the result and the write. All output therefore goes
    through a daemon worker; the main thread only enqueues, and results are persisted
    before any line is printed.
    """

    def __init__(self) -> None:
        self._q: "queue.Queue[str | None]" = queue.Queue()
        self._t = threading.Thread(target=self._run, name="console", daemon=True)
        self._t.start()

    def _run(self) -> None:
        while True:
            line = self._q.get()
            if line is None:
                return
            sys.stdout.write(line)
            sys.stdout.flush()

    def say(self, msg: str) -> None:
        self._q.put(msg + "\n")

    def stop(self) -> None:
        self._q.put(None)
        # Bounded: if stdout is still wedged, the daemon thread dies with the process
        # and everything that matters is already on disk.
        self._t.join(5)


def sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout.strip()
    except Exception:  # noqa: BLE001 — provenance is best-effort, not a hard dependency
        return "unknown"


def call(url: str, payload: dict, timeout: int = HTTP_TIMEOUT_S):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    if isinstance(data, list):
        data = data[0]
    return data, elapsed_ms


def total_cost(value) -> float:
    """Naive and hybrid report a flat costUsd; the rerank pipelines break it out."""
    if isinstance(value, dict):
        return float(value.get("total", 0.0))
    return float(value or 0.0)


def load_chunk_text() -> dict:
    """line-start -> full chunk text.

    The pipelines return a 220-character preview, enough to eyeball a ranking but not
    to judge faithfulness against. Full text is joined back on so the contexts handed
    to the scorers are exactly what the generator saw.
    """
    data, _ = call(DUMP_URL, {})
    return {c["from"]: c["content"] for c in data["chunks"]}


def select(questions: list[dict], args) -> list[dict]:
    out = questions
    if args.category:
        wanted = {c.strip() for c in args.category.split(",")}
        out = [q for q in out if q["category"] in wanted]
    if args.difficulty:
        wanted = {d.strip() for d in args.difficulty.split(",")}
        out = [q for q in out if q["difficulty"] in wanted]
    if args.questions:
        wanted = {q.strip() for q in args.questions.split(",")}
        out = [q for q in out if q["id"] in wanted]
    if args.limit:
        out = out[: args.limit]
    return out


def run_one(url, question, chunk_text, reg, throttle, log):
    """Call a pipeline once, with retries for transient failures."""
    last_error = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            data, ms = call(url, {"question": question["question"]})
        except RETRYABLE as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            log(f"    {question['id']} attempt {attempt}/{MAX_ATTEMPTS} failed: {last_error}")
            if attempt < MAX_ATTEMPTS:
                # Back off further than the throttle: the usual cause is a rate limit
                # whose window has to drain before the next call can succeed.
                time.sleep(max(RETRY_BACKOFF_S, throttle))
            continue
        except Exception as exc:  # noqa: BLE001 — a malformed response is not transient
            # One bad response must never kill the run: record it and move on.
            return None, f"{type(exc).__name__}: {exc}"

        retrieved = data.get("retrieved", [])
        lines = [h.get("lines", {}).get("from") for h in retrieved]
        return {
            "question": question["question"],
            "answer": data.get("answer"),
            "retrieved_chunks": [reg["by_line_from"].get(ln) for ln in lines],
            "retrieved_lines": lines,
            "contexts": [chunk_text.get(ln, "") for ln in lines],
            "latency_ms": ms,
            "cost_usd": total_cost(data.get("costUsd")),
            "cost_breakdown": data.get("costUsd") if isinstance(data.get("costUsd"), dict) else None,
            "attempts": attempt,
        }, None
    return None, last_error


def persist(run_dir: pathlib.Path, runs: dict) -> None:
    """Write runs.json atomically; the previous version survives a crash."""
    tmp = run_dir / "runs.json.tmp"
    tmp.write_text(json.dumps(runs, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, run_dir / "runs.json")


def main() -> None:
    ap = argparse.ArgumentParser(description="Run a benchmark dataset through pipelines.")
    ap.add_argument("--dataset", default="benchmark_v1")
    ap.add_argument("--pipelines", default="all", help="'all' or a comma-separated subset")
    ap.add_argument("--category", help="comma-separated categories to include")
    ap.add_argument("--difficulty", help="comma-separated difficulties to include")
    ap.add_argument("--questions", help="comma-separated question ids to include")
    ap.add_argument("--limit", type=int, help="stop after N questions")
    ap.add_argument("--resume", help="run_id to fill in; only missing/failed pairs are called")
    args = ap.parse_args()

    names = list(PIPELINES) if args.pipelines == "all" else [p.strip() for p in args.pipelines.split(",")]
    unknown = [n for n in names if n not in PIPELINES]
    if unknown:
        sys.exit(f"unknown pipeline(s): {', '.join(unknown)}")

    dataset_path = DATASETS / f"{args.dataset}.json"
    if not dataset_path.exists():
        sys.exit(f"no dataset at {dataset_path}")
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    questions = select(dataset["questions"], args)
    if not questions:
        sys.exit("no questions matched the given filters")

    console = Console()
    reg = registry.load()
    # Resolve and validate the labels file before anything runs: a run over v2 scored
    # against v1 labels would be provenance-lying and crash at scoring time.
    labels_path, _ = labels_for(args.dataset)

    if args.resume:
        run_dir = REPORTS / args.resume
        if not run_dir.exists():
            sys.exit(f"no run at {run_dir}")
        runs = json.loads((run_dir / "runs.json").read_text(encoding="utf-8"))
        manifest_path = run_dir / "manifest.json"
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            run_dataset = manifest["dataset"]
        else:
            # The original run was killed before its final write; provenance has to
            # come from the directory name and from what was already persisted.
            parts = run_dir.name.split("__")
            if len(parts) != 3:
                sys.exit(f"cannot parse interrupted run dir name: {run_dir.name}")
            _, run_dataset, run_sha = parts
            # Order by the full dataset, not by the resumed run's filters: recorded
            # ids may be filtered out of `questions` while the run must stay complete.
            pos = {q["id"]: i for i, q in enumerate(dataset["questions"])}
            recorded = sorted(
                {qid for per in runs.values() for qid in per},
                key=lambda qid: pos.get(qid, len(pos)),
            )
            manifest = {
                "run_id": args.resume,
                "started_at": dt.datetime.strptime(
                    parts[0], "%Y%m%dT%H%M%S"
                ).astimezone().isoformat(timespec="seconds"),
                "dataset": run_dataset,
                "dataset_sha256": sha256_file(dataset_path),
                "labels_file": labels_path.name,
                "labels_sha256": sha256_file(labels_path),
                "chunk_registry_sha256": reg["content_sha256"],
                "git_commit": run_sha,
                "pipelines": list(runs),
                "filters": None,
                "question_ids": recorded,
                "throttle_s": {n: THROTTLE_S.get(n, 0.0) for n in runs},
                "resumed": True,
                "note": ("Interrupted before its final write; manifest reconstructed "
                         "by --resume from the directory name and runs.json."),
            }
        if run_dataset != args.dataset:
            sys.exit(
                f"--resume {args.resume} belongs to dataset '{run_dataset}', "
                f"got --dataset {args.dataset}"
            )
        run_id = args.resume
    else:
        stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
        run_id = f"{stamp}__{args.dataset}__{git_sha()}"
        run_dir = REPORTS / run_id
        runs, manifest = {}, {
            "run_id": run_id,
            "started_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dataset": args.dataset,
            "dataset_sha256": sha256_file(dataset_path),
            "labels_file": labels_path.name,
            "labels_sha256": sha256_file(labels_path),
            "chunk_registry_sha256": reg["content_sha256"],
            "git_commit": git_sha(),
            "pipelines": names,
            "filters": {k: getattr(args, k) for k in ("category", "difficulty", "questions", "limit")},
            "question_ids": [q["id"] for q in questions],
            "throttle_s": {n: THROTTLE_S.get(n, 0.0) for n in names},
        }
    run_dir.mkdir(parents=True, exist_ok=True)

    chunk_text = load_chunk_text()
    console.say(f"run_id: {run_id}")
    console.say(f"{len(questions)} questions x {len(names)} pipelines")

    for name in names:
        url, throttle = PIPELINES[name], THROTTLE_S.get(name, 0.0)
        runs.setdefault(name, {})
        console.say(f"\n{name}")
        # On resume the pipeline already has history, so the inter-call pause still
        # applies to the first question that is actually called.
        first = not runs[name]
        for q in questions:
            existing = runs[name].get(q["id"])
            if args.resume and existing and "error" not in existing:
                continue
            if throttle and not first:
                time.sleep(throttle)
            first = False

            result, error = run_one(url, q, chunk_text, reg, throttle, console.say)
            if error:
                runs[name][q["id"]] = {"error": error}
            else:
                runs[name][q["id"]] = result

            # Persisted before any console line, atomically: a stalled terminal can
            # never lose a result that was already paid for, and a wedged stdout can
            # never stall the run with data still unwritten.
            try:
                persist(run_dir, runs)
            except OSError as exc:
                console.say(f"  WARNING: could not persist runs.json: {exc}")

            if error:
                console.say(f"  {q['id']:>4} FAILED after {MAX_ATTEMPTS} attempts: {error}")
            else:
                retry = "" if result["attempts"] == 1 else f"  (attempt {result['attempts']})"
                console.say(f"  {q['id']:>4} {result['latency_ms']:>6} ms  ${result['cost_usd']:.6f}{retry}")

        ok = [r for r in runs[name].values() if "error" not in r]
        failed = len(runs[name]) - len(ok)
        console.say(f"  {len(ok)}/{len(runs[name])} ok" + (f", {failed} failed" if failed else "")
              + f", total ${sum(r['cost_usd'] for r in ok):.6f}")

    manifest["finished_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    manifest["totals"] = {
        name: {
            "ok": sum(1 for r in per_q.values() if "error" not in r),
            "failed": sum(1 for r in per_q.values() if "error" in r),
            "cost_usd": round(sum(r["cost_usd"] for r in per_q.values() if "error" not in r), 6),
        }
        for name, per_q in runs.items()
    }
    try:
        tmp = run_dir / "manifest.json.tmp"
        tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        os.replace(tmp, run_dir / "manifest.json")
    except OSError as exc:
        console.say(f"WARNING: could not write manifest.json: {exc}")
    console.say(f"\nwrote {run_dir}")
    console.stop()
    # Everything that matters is on disk. Returning normally makes CPython flush
    # sys.stdout at shutdown, and a wedged stdout pipe would block that flush —
    # the run would be complete but the process would never exit. Exit without
    # the interpreter's final stdout flush; the daemon console thread is simply
    # abandoned.
    os._exit(0)


if __name__ == "__main__":
    main()
