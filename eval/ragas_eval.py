"""RAGAS scoring of the recorded pipeline runs.

Reads eval/runs.json — it never calls the pipelines itself, so re-scoring costs
only the judge. Four metrics:

  faithfulness       is the answer grounded in the retrieved contexts?
  answer_relevancy   does the answer address the question that was asked?
  context_precision  are the retrieved contexts the ones the reference needed?
  context_recall     does the retrieved context cover the reference answer?

The last two are reference-based and read `reference` from ground_truth.json,
which was built by hand from the indexed corpus (see the provenance note there).

The judge is gpt-4o-mini — the same model that generates answers in the rerank
pipeline. That is a real limitation: a model grading output from itself is a
lenient judge, and faithfulness scores in particular should be read as a floor on
obvious ungroundedness rather than an independent verdict.
"""

import asyncio
import json
import os
import pathlib
import sys

import openai
from ragas.embeddings import OpenAIEmbeddings
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    AnswerRelevancy,
    ContextPrecisionWithReference,
    ContextRecall,
    Faithfulness,
)

HERE = pathlib.Path(__file__).parent
JUDGE_MODEL = "gpt-4o-mini"
EMBED_MODEL = "text-embedding-3-small"
# USD per 1M tokens.
PRICE_IN, PRICE_OUT, PRICE_EMBED = 0.15, 0.60, 0.02

USAGE = {"prompt": 0, "completion": 0, "embed": 0, "calls": 0}


def instrument() -> None:
    """Count every token the judge spends.

    RAGAS does not surface usage, and an evaluation whose own cost is unknown is
    not much of a cost comparison. Wrapping the two client methods it calls is the
    least invasive way to get exact numbers rather than estimates.
    """
    chat_create = openai.resources.chat.completions.AsyncCompletions.create
    embed_create = openai.resources.embeddings.AsyncEmbeddings.create

    async def counted_chat(self, *args, **kwargs):
        res = await chat_create(self, *args, **kwargs)
        usage = getattr(res, "usage", None)
        if usage:
            USAGE["prompt"] += usage.prompt_tokens or 0
            USAGE["completion"] += usage.completion_tokens or 0
            USAGE["calls"] += 1
        return res

    async def counted_embed(self, *args, **kwargs):
        res = await embed_create(self, *args, **kwargs)
        usage = getattr(res, "usage", None)
        if usage:
            USAGE["embed"] += usage.total_tokens or 0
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


async def score_one(metrics, question, reference, run):
    """Score a single (question, pipeline) pair, metric by metric.

    Each metric is guarded separately: a judge that fails to return parseable JSON
    for one metric must not discard the other three, and a None is honest where a
    zero would silently drag an average down.
    """
    faith, relev, prec, recall = metrics
    contexts = [c for c in run["contexts"] if c]
    answer = run["answer"] or ""
    out = {}

    async def guarded(name, coro):
        try:
            out[name] = float((await coro).value)
        except Exception as exc:  # noqa: BLE001
            print(f"      {name}: FAILED ({type(exc).__name__})")
            out[name] = None

    await guarded(
        "faithfulness",
        faith.ascore(user_input=question, response=answer, retrieved_contexts=contexts),
    )
    await guarded("answer_relevancy", relev.ascore(user_input=question, response=answer))
    await guarded(
        "context_precision",
        prec.ascore(user_input=question, reference=reference, retrieved_contexts=contexts),
    )
    await guarded(
        "context_recall",
        recall.ascore(user_input=question, retrieved_contexts=contexts, reference=reference),
    )
    return out


def require_key() -> str:
    """Return the evaluation key, or refuse to run.

    This machine already carries an unrelated user-level OPENAI_API_KEY from another
    project. Trusting whatever is in the ambient environment would quietly bill that
    key and silently defeat the point of giving the harness its own credential — and
    it would fail invisibly, with correct-looking results. So the launcher has to
    vouch that the value came from this repository's .env.
    """
    if os.environ.get("RAG_ENGINE_EVAL_KEY_SOURCE") != "dotenv":
        sys.exit(
            "Refusing to run: the OPENAI_API_KEY in this environment was not loaded "
            "from the repository's .env file.\n"
            "The ambient environment has an unrelated user-level OPENAI_API_KEY that "
            "would be used instead, billing the wrong key.\n"
            "Run the harness through:  .\\eval\\run_eval.ps1"
        )
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        sys.exit("OPENAI_API_KEY is not set. Add it to .env and re-run via run_eval.ps1.")
    return key


async def main(pipelines):
    key = require_key()
    instrument()
    # One client, constructed from the vouched-for key rather than left to pick the
    # ambient variable up on its own.
    client = openai.AsyncOpenAI(api_key=key)
    llm = llm_factory(JUDGE_MODEL, client=client)
    emb = OpenAIEmbeddings(client=client, model=EMBED_MODEL)
    metrics = (
        Faithfulness(llm=llm),
        AnswerRelevancy(llm=llm, embeddings=emb),
        ContextPrecisionWithReference(llm=llm),
        ContextRecall(llm=llm),
    )

    gt = json.loads((HERE / "ground_truth.json").read_text(encoding="utf-8"))
    runs = json.loads((HERE / "runs.json").read_text(encoding="utf-8"))
    references = {q["id"]: q["reference"] for q in gt["questions"]}
    questions = {q["id"]: q["question"] for q in gt["questions"]}

    out_path = HERE / "metrics_ragas.json"
    results = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}

    for name in pipelines:
        print(f"\n{name}")
        per_question = {}
        for qid, run in runs.get(name, {}).items():
            if "error" in run:
                continue
            scores = await score_one(metrics, questions[qid], references[qid], run)
            per_question[qid] = scores
            shown = " ".join(
                f"{k[:4]}={'  n/a' if v is None else f'{v:.2f}'}" for k, v in scores.items()
            )
            print(f"   {qid:>3} {shown}")

        means = {}
        for metric in ("faithfulness", "answer_relevancy", "context_precision", "context_recall"):
            vals = [s[metric] for s in per_question.values() if s.get(metric) is not None]
            means[metric] = sum(vals) / len(vals) if vals else None
            means[f"{metric}_scored"] = len(vals)
        results[name] = {"per_question": per_question, "means": means}

    results["_judge"] = {
        "model": JUDGE_MODEL,
        "prompt_tokens": USAGE["prompt"],
        "completion_tokens": USAGE["completion"],
        "embedding_tokens": USAGE["embed"],
        "api_calls": USAGE["calls"],
        "cost_usd": round(judge_cost(), 6),
    }
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\njudge cost: ${judge_cost():.4f} over {USAGE['calls']} API calls")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["naive", "hybrid", "rerank_llm"]))
