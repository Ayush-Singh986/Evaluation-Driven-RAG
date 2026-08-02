# Evaluation harness — FROZEN

> Superseded by [`evaluation/`](../evaluation/README.md). This directory produced every
> number in `docs/RESULTS.md` and is kept unchanged so those results stay reproducible by
> the code that made them. Do not modify it; add new work to `evaluation/`.


Measures the retrieval strategies against each other on a fixed question set. Its own
virtualenv, its own credential, no contact with the n8n container beyond calling the
same webhooks a user would.

## Credential separation

The harness uses `OPENAI_API_KEY` from `C:\rag-engine\.env` — a **different key** from
the one inside the n8n credential that runs the pipelines, so the judge can be revoked
without touching the pipeline.

This machine already has an unrelated user-level `OPENAI_API_KEY` from another project.
`ragas_eval.py` therefore refuses to run unless `run_eval.ps1` has vouched that the value
came from this repository's `.env`. Without that guard the harness would silently bill
the wrong key and still produce correct-looking numbers.

Never invoke `ragas_eval.py` directly. Use `run_eval.ps1`.

## Running it

```powershell
python .\eval\run_pipelines.py naive hybrid rerank_llm   # calls the webhooks, writes runs.json
python .\eval\metrics_retrieval.py                       # Recall@5 and MRR — no LLM, free
.\eval\run_eval.ps1                                      # RAGAS metrics — costs judge tokens
```

`run_pipelines.py` records raw results; scoring reads them back. Re-scoring never re-runs
the pipelines, so a metric change costs nothing.

## Files

| File | Holds |
| ---- | ----- |
| `ground_truth.json` | 10 questions, reference answers, hand-marked relevant chunks |
| `run_pipelines.py` | Calls the webhooks, measures latency and cost, writes `runs.json` |
| `metrics_retrieval.py` | Recall@5, MRR — deterministic, no judge |
| `ragas_eval.py` | Faithfulness, answer relevancy, context precision, context recall |
| `run_eval.ps1` | Loads the key from `.env` and launches the scorer |
| `runs.json`, `metrics_*.json` | Results, committed as evidence |

## Ground truth

Built by reading the **92 indexed chunks** (workflow `07 — Dump chunks`), not the PDF and
not from outside knowledge — what the retriever can possibly return is exactly what is in
that table. Reference answers only restate text present in the corpus. Relevant chunks
were marked by hand; where a question is answerable from a body section, an appendix and
the glossary, all of them are marked, so recall is not penalised for finding a different
correct source.

This is a hand-built set for a portfolio project, not an authoritative benchmark. The
relevance judgements are the author's.

## Known limitations

- **The judge is `gpt-4o-mini`**, the same model that generates the answers. A model
  grading its own output is a lenient judge; read faithfulness as a floor on obvious
  ungroundedness, not an independent verdict.
- **Recall@5 is recall over the whole relevant set**, not capped at 1.0. Q9 has 8 relevant
  chunks and 5 slots, so its ceiling is 0.625 by construction. The number compares
  pipelines, not questions.
- **10 questions is a small set.** Differences of a few points are noise; only large,
  consistent gaps mean anything.
- **Latency is wall-clock from outside n8n**, including HTTP and queueing. Comparable
  across pipelines, not a server-side timing.
