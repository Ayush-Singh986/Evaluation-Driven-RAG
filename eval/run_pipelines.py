"""Run every evaluation question through every pipeline and record what came back.

Deliberately dumb: it calls the same webhooks a user would, measures wall-clock
latency from outside n8n, and writes raw results to disk. No metrics are computed
here — scoring is a separate step so a scoring change never requires paying for
the pipeline runs again.
"""

import json
import pathlib
import sys
import time

import urllib.request

BASE = "http://127.0.0.1:5681/webhook"
HERE = pathlib.Path(__file__).parent

PIPELINES = {
    "naive": f"{BASE}/query-naive",
    "hybrid": f"{BASE}/query-hybrid",
    "rerank_llm": f"{BASE}/query-rerank-llm",
    "rerank_cohere": f"{BASE}/query-rerank-cohere",
}

# Seconds to wait between questions, per pipeline. A Cohere trial key allows 10 API
# calls per minute; ten questions back to back exhausts it and the last few come back
# as HTTP 500 from n8n. The pause happens between calls, never inside the measured
# window, so latency stays comparable with the unthrottled pipelines.
THROTTLE_S = {"rerank_cohere": 8.0}


def call(url: str, payload: dict, timeout: int = 180):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}
    )
    started = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    # Measured outside n8n, so it includes queueing and HTTP overhead the same way
    # for every pipeline. Comparable across pipelines; not a server-side timing.
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    if isinstance(data, list):
        data = data[0]
    return data, elapsed_ms


def total_cost(value) -> float:
    """Naive and hybrid report a flat costUsd; the rerank pipelines break it out."""
    if isinstance(value, dict):
        return float(value.get("total", 0.0))
    return float(value or 0.0)


def load_chunks() -> dict:
    """Map line-start -> full chunk text, via workflow 07.

    The pipelines return a 220-character preview, which is enough to eyeball a
    ranking but not enough to judge faithfulness against. The full text is fetched
    once from the store and joined back on, so the contexts handed to RAGAS are
    exactly what the generator saw.
    """
    data, _ = call(f"{BASE}/dump-chunks", {})
    return {c["from"]: c["content"] for c in data["chunks"]}


def main(names):
    gt = json.loads((HERE / "ground_truth.json").read_text(encoding="utf-8"))
    chunks = load_chunks()
    print(f"loaded {len(chunks)} chunks for context reconstruction")
    out_path = HERE / "runs.json"
    runs = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}

    for name in names:
        url = PIPELINES[name]
        throttle = THROTTLE_S.get(name, 0.0)
        runs.setdefault(name, {})
        for i, q in enumerate(gt["questions"]):
            if throttle and i:
                time.sleep(throttle)
            try:
                data, ms = call(url, {"question": q["question"]})
            except Exception as exc:  # noqa: BLE001 — one bad question must not lose the rest
                print(f"  {q['id']:>3} FAILED: {exc}")
                runs[name][q["id"]] = {"error": str(exc)}
                continue

            retrieved = data.get("retrieved", [])
            # loc.lines.from is the join key: the naive pipeline's vector-store node
            # never exposes the row id, so line ranges are the only identifier all
            # three pipelines share.
            lines = [h.get("lines", {}).get("from") for h in retrieved]
            runs[name][q["id"]] = {
                "question": q["question"],
                "answer": data.get("answer"),
                "retrieved_lines": lines,
                "contexts": [chunks.get(ln, "") for ln in lines],
                "latency_ms": ms,
                "cost_usd": total_cost(data.get("costUsd")),
                "cost_breakdown": data.get("costUsd")
                if isinstance(data.get("costUsd"), dict)
                else None,
            }
            print(f"  {q['id']:>3} {ms:>6} ms  ${runs[name][q['id']]['cost_usd']:.6f}")

        got = [r for r in runs[name].values() if "error" not in r]
        print(
            f"{name}: {len(got)}/{len(gt['questions'])} ok, "
            f"total ${sum(r['cost_usd'] for r in got):.6f}"
        )

    out_path.write_text(json.dumps(runs, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    requested = sys.argv[1:] or ["naive", "hybrid", "rerank_llm"]
    unknown = [n for n in requested if n not in PIPELINES]
    if unknown:
        sys.exit(f"unknown pipeline(s): {', '.join(unknown)}")
    main(requested)
