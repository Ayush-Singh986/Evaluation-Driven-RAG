"""RAGAS scoring of a recorded run, concurrently.

Reads a run directory; never calls the pipelines. Re-scoring costs only judge tokens.

    .\\evaluation\\score.ps1 <run_id>
    .\\evaluation\\score.ps1 <run_id> --pipelines naive,hybrid --concurrency 12

Why concurrency: the frozen scorer awaited one metric at a time, spending ~13 judge
calls per (question, pipeline) pair strictly in series. Thirty pairs took about half an
hour. A hundred questions across four pipelines is 400 pairs — roughly 5 200 sequential
calls, or several hours per run, which is what made a 100-question benchmark impractical
rather than merely expensive.

Judge model is gpt-4o-mini, the same model that generates answers in three of the four
pipelines. A model grading its own output is a lenient judge; faithfulness is a floor on
obvious ungroundedness, not an independent verdict.

Re-running is a refill, not a redo: pairs whose four metrics already scored are skipped,
so a rate-limited session (this judge throttles at 200 000 tokens/min) can be completed
by simply running the same command again at a lower concurrency. Delete
`metrics_ragas.json` to force a full re-score.
"""

import argparse
import asyncio
import json
import os
import pathlib
import sys
import time

import openai
from ragas.embeddings import OpenAIEmbeddings
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    AnswerRelevancy,
    ContextPrecisionWithReference,
    ContextRecall,
    Faithfulness,
)

ROOT = pathlib.Path(__file__).resolve().parents[2]
REPORTS = ROOT / "evaluation" / "reports"
DATASETS = ROOT / "evaluation" / "datasets"

JUDGE_MODEL = "gpt-4o-mini"
EMBED_MODEL = "text-embedding-3-small"
PRICE_IN, PRICE_OUT, PRICE_EMBED = 0.15, 0.60, 0.02

USAGE = {"prompt": 0, "completion": 0, "embed": 0, "calls": 0}
_usage_lock = asyncio.Lock()


def instrument() -> None:
    """Count every token the judge spends.

    RAGAS does not surface usage, and an evaluation whose own cost is unknown is not
    much of a cost comparison. The lock matters now that calls overlap: `+=` on a shared
    dict is not atomic across await points.
    """
    chat_create = openai.resources.chat.completions.AsyncCompletions.create
    embed_create = openai.resources.embeddings.AsyncEmbeddings.create

    async def counted_chat(self, *args, **kwargs):
        res = await chat_create(self, *args, **kwargs)
        if getattr(res, "usage", None):
            async with _usage_lock:
                USAGE["prompt"] += res.usage.prompt_tokens or 0
                USAGE["completion"] += res.usage.completion_tokens or 0
                USAGE["calls"] += 1
        return res

    async def counted_embed(self, *args, **kwargs):
        res = await embed_create(self, *args, **kwargs)
        if getattr(res, "usage", None):
            async with _usage_lock:
                USAGE["embed"] += res.usage.total_tokens or 0
                USAGE["calls"] += 1
        return res

    openai.resources.chat.completions.AsyncCompletions.create = counted_chat
    openai.resources.embeddings.AsyncEmbeddings.create = counted_embed


def judge_cost() -> float:
    return (
        USAGE["prompt"] / 1e6 * PRICE_IN
        + USAGE["completion"] / 1e6 * PRICE_OUT
        + USAGE["embed"] / 1e6 * PRICE_EMBED
    )


def require_key() -> str:
    """Return the evaluation key, or refuse to run.

    This machine carries an unrelated user-level OPENAI_API_KEY from another project.
    Trusting the ambient environment would quietly bill that key and defeat the point of
    giving the harness its own credential — and it would fail invisibly, with
    correct-looking results. The launcher has to vouch that the value came from .env.
    """
    if os.environ.get("RAG_ENGINE_EVAL_KEY_SOURCE") != "dotenv":
        sys.exit(
            "Refusing to run: OPENAI_API_KEY was not loaded from the repository's "
            ".env file.\n"
            "This machine has an unrelated user-level OPENAI_API_KEY that would be used "
            "instead, billing the wrong key.\n"
            "Run through:  .\\evaluation\\score.ps1 <run_id>"
        )
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        sys.exit("OPENAI_API_KEY is not set. Add it to .env and re-run via score.ps1.")
    return key


async def score_pair(metrics, sem, question, reference, run):
    """Score one (question, pipeline) pair.

    The four metrics run concurrently against each other as well: they share no state,
    and it is three quarters of the available parallelism inside a single pair.
    """
    faith, relev, prec, recall = metrics
    contexts = [c for c in run["contexts"] if c]
    answer = run["answer"] or ""

    async def guarded(name, coro):
        # Each metric is guarded separately: a judge that returns unparseable output for
        # one must not discard the other three, and None is honest where a zero would
        # silently drag an average down.
        async with sem:
            try:
                return name, float((await coro).value)
            except Exception as exc:  # noqa: BLE001
                return name, None, type(exc).__name__

    results = await asyncio.gather(
        guarded("faithfulness", faith.ascore(user_input=question, response=answer,
                                             retrieved_contexts=contexts)),
        guarded("answer_relevancy", relev.ascore(user_input=question, response=answer)),
        guarded("context_precision", prec.ascore(user_input=question, reference=reference,
                                                 retrieved_contexts=contexts)),
        guarded("context_recall", recall.ascore(user_input=question,
                                                retrieved_contexts=contexts,
                                                reference=reference)),
    )
    scores, errors = {}, {}
    for item in results:
        name, value = item[0], item[1]
        scores[name] = value
        if len(item) == 3:
            errors[name] = item[2]
    return scores, errors


async def main() -> None:
    ap = argparse.ArgumentParser(description="Score a run with RAGAS.")
    ap.add_argument("run_id")
    ap.add_argument("--pipelines", default="all")
    ap.add_argument("--concurrency", type=int, default=8,
                    help="max in-flight judge calls; raise until rate limits bite")
    args = ap.parse_args()

    key = require_key()
    run_dir = REPORTS / args.run_id
    if not (run_dir / "runs.json").exists():
        sys.exit(f"no runs.json at {run_dir}")

    runs = json.loads((run_dir / "runs.json").read_text(encoding="utf-8"))
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    dataset = json.loads(
        (DATASETS / f"{manifest['dataset']}.json").read_text(encoding="utf-8")
    )
    references = {q["id"]: q["reference_answer"] for q in dataset["questions"]}
    questions = {q["id"]: q["question"] for q in dataset["questions"]}

    names = list(runs) if args.pipelines == "all" else [p.strip() for p in args.pipelines.split(",")]

    instrument()
    client = openai.AsyncOpenAI(api_key=key)
    llm = llm_factory(JUDGE_MODEL, client=client)
    emb = OpenAIEmbeddings(client=client, model=EMBED_MODEL)
    metrics = (
        Faithfulness(llm=llm),
        AnswerRelevancy(llm=llm, embeddings=emb),
        ContextPrecisionWithReference(llm=llm),
        ContextRecall(llm=llm),
    )
    sem = asyncio.Semaphore(args.concurrency)

    out_path = run_dir / "metrics_ragas.json"
    results = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    # Accumulate rather than overwrite. The frozen scorer replaced this field on every
    # session, so a run scored in two passes reported only the second one's cost.
    prior = results.pop("_judge", None)

    started = time.perf_counter()
    pending = []
    for name in names:
        for qid, run in runs.get(name, {}).items():
            if "error" in run:
                continue
            # Refill semantics: a pair whose four metrics are all already scored is not
            # re-scored. A rate-limited session leaves nulls behind; re-running the
            # scorer fills exactly those instead of paying twice for what succeeded.
            # To re-score a run from scratch on purpose, delete metrics_ragas.json.
            existing = results.get(name, {}).get("per_question", {}).get(qid, {})
            if all(
                existing.get(m) is not None
                for m in ("faithfulness", "answer_relevancy", "context_precision", "context_recall")
            ):
                continue
            pending.append((name, qid, run))

    print(f"{len(pending)} pairs, concurrency {args.concurrency}")
    scored = await asyncio.gather(*[
        score_pair(metrics, sem, questions[qid], references[qid], run)
        for _, qid, run in pending
    ])

    failures = 0
    for (name, qid, _), (scores, errors) in zip(pending, scored):
        results.setdefault(name, {}).setdefault("per_question", {})[qid] = scores
        for metric, kind in errors.items():
            failures += 1
            print(f"  {name}/{qid} {metric}: FAILED ({kind})")

    for name in names:
        per_q = results.get(name, {}).get("per_question", {})
        means = {}
        for metric in ("faithfulness", "answer_relevancy", "context_precision", "context_recall"):
            vals = [s[metric] for s in per_q.values() if s.get(metric) is not None]
            means[metric] = sum(vals) / len(vals) if vals else None
            means[f"{metric}_scored"] = len(vals)
        results[name]["means"] = means
        shown = " ".join(
            f"{m[:4]}={'n/a' if means[m] is None else f'{means[m]:.3f}'}"
            for m in ("faithfulness", "answer_relevancy", "context_precision", "context_recall")
        )
        print(f"{name:<16}{shown}")

    elapsed = time.perf_counter() - started
    results["_judge"] = {
        "model": JUDGE_MODEL,
        "prompt_tokens": USAGE["prompt"] + (prior or {}).get("prompt_tokens", 0),
        "completion_tokens": USAGE["completion"] + (prior or {}).get("completion_tokens", 0),
        "embedding_tokens": USAGE["embed"] + (prior or {}).get("embedding_tokens", 0),
        "api_calls": USAGE["calls"] + (prior or {}).get("api_calls", 0),
        "cost_usd": round(judge_cost() + (prior or {}).get("cost_usd", 0.0), 6),
        "sessions": (prior or {}).get("sessions", 0) + 1,
        "concurrency": args.concurrency,
    }
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print(f"\n{len(pending)} pairs in {elapsed:.0f}s "
          f"({elapsed / max(len(pending), 1):.1f}s per pair), "
          f"{USAGE['calls']} calls, ${judge_cost():.4f} this session")
    if failures:
        print(f"{failures} metric evaluations failed and are recorded as null")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
