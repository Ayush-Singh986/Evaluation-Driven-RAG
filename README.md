# rag-engine

A RAG pipeline built to be **measured**, not demoed. Four retrieval strategies over the
same corpus, the same embeddings and the same generator, scored on a 100-question
benchmark — so the only variable is retrieval.

n8n orchestrates. Supabase (Postgres + pgvector) stores. OpenAI embeds and generates.

## The comparison

Corpus: `NIST.CSWP.29.pdf` — NIST Cybersecurity Framework 2.0, 92 chunks of 1000
characters with 150 overlap, `text-embedding-3-small` at 1536 dimensions.
Generator: `gpt-4o-mini`, temperature 0, top-5 context, prompt byte-identical across
pipelines.

| Pipeline | Retrieval |
| -------- | --------- |
| **Naive** | Cosine similarity only (`match_documents`) |
| **Hybrid** | Vector + Postgres full-text, fused by Reciprocal Rank Fusion |
| **Hybrid + LLM rerank** | 20 hybrid candidates scored listwise by `gpt-4o-mini`, top 5 kept |
| **Hybrid + Cohere rerank** | Same 20 candidates, scored by `rerank-v3.5` |

| Metric | Naive | Hybrid | + GPT-4o-mini | + Cohere |
| ------ | ----- | ------ | ------------- | -------- |
| Recall@5 | 0.590 | 0.658 | **0.785** | 0.764 |
| MRR | 0.597 | 0.668 | **0.810** | 0.744 |
| Faithfulness | 0.833 | 0.872 | **0.890** | 0.875 |
| Answer relevancy | 0.645 | 0.677 | 0.693 | **0.713** |
| Context precision | 0.730 | 0.760 | **0.850** | 0.846 |
| Context recall | 0.848 | 0.912 | 0.936 | **0.944** |
| Latency (ms) | **2 243** | 3 094 | 5 340 | 3 344 |
| Cost / query | **US$0.000206** | US$0.000218 | US$0.000878 | US$0.002219 |

The headline is not that reranking wins. It is that **no pipeline is uniformly
superior** — the LLM reranker wins 4 of 6 quality metrics, Cohere wins answer
relevancy and context recall (and dominates multi-hop questions), hybrid is the best
value without reranking, and naive only wins on cost and latency.

## Evaluation & Benchmark

The project is built to be **measured, not demoed**. Two versioned benchmarks, fully
reproducible from the repository:

- **v1 — 10 questions**: first measurement of the four pipelines, hand-marked ground
  truth. Runs `20260802T133911__benchmark_v1__0fe0aed` and
  `20260802T134357__benchmark_v1__b2f8321`.
- **v2 — 100 questions** (`benchmark_extended_v2`): 7 question categories
  (single-chunk, multi-chunk, multi-hop, table lookup, adversarial, ambiguous,
  negative), 3 difficulty levels. Run
  `20260802T142452__benchmark_extended_v2__e21536f`.

**Pipelines evaluated**: the four in the table above — naive vector search, hybrid
vector + full-text (RRF), hybrid + LLM rerank (`gpt-4o-mini`), hybrid + Cohere rerank
(`rerank-v3.5`). Same embeddings, same generator, same prompt: retrieval is the only
variable.

**Main results (100 questions)**: `rerank_llm` is the best default (best human-scored
retrieval and grounding, middle cost); Cohere is a specialist in multi-hop composition
and context completeness at 2.5× the cost; hybrid is the cheapest real improvement;
naive is the cheapest thing that works. Answer relevancy barely moves across a 10×
cost spread — **better retrieval buys grounding, not correctness**.

- Full technical report: **[`docs/RAG_BENCHMARK_REPORT.md`](docs/RAG_BENCHMARK_REPORT.md)**
- Engineering history and how to reproduce: **[`docs/RESULTS.md`](docs/RESULTS.md)**
- Charts: `docs/assets/*.svg` (dependency-free, regenerable via
  `python -m evaluation.exports.charts <run_id>`)

## Layout

| Path | Holds |
| ---- | ----- |
| `docker-compose.yml` | The dedicated n8n instance |
| `docs-prueba/` | Source PDFs, mounted read-only |
| `sql/` | Statements to run in Supabase, numbered, in application order |
| `workflows/` | Exported n8n workflow JSON, so the pipeline is reviewable |
| `eval/` | Python evaluation harness — its own venv and its own credential |
| `docs/` | `RAG_BENCHMARK_REPORT.md` (full report), `RESULTS.md` (history + reproducible benchmarks), `HANDOFF.md` (state), `assets/` (charts) |

## Workflows

| # | Name | Webhook |
| - | ---- | ------- |
| 00 | Reset documents table | `POST /webhook/reset-documents` |
| 01 | Ingest NIST CSF 2.0 | `POST /webhook/ingest-nist-csf` |
| 02 | Verify ingestion | `POST /webhook/verify-ingestion` |
| 03 | Query naive (baseline) | `POST /webhook/query-naive` |
| 04 | Query hybrid | `POST /webhook/query-hybrid` |
| 05 | Retrieval diagnostic (no generation) | `POST /webhook/retrieval-diagnostic` |
| 06 | Query hybrid + LLM rerank | `POST /webhook/query-rerank-llm` |
| 07 | Dump chunks (eval support) | `POST /webhook/dump-chunks` |
| 08 | Query hybrid + Cohere rerank | `POST /webhook/query-rerank-cohere` |

All take `{ "question": "..." }` and return the answer alongside the chunks that produced
it, their scores, token usage and cost.

## Running it

```powershell
docker compose up -d                 # n8n on 127.0.0.1:5681
# run sql/001, sql/002, sql/003 in the Supabase SQL editor, in order
# import workflows/*.json, then:
curl -X POST http://127.0.0.1:5681/webhook/query-hybrid `
     -H "Content-Type: application/json" `
     -d '{"question":"What are the four CSF Tiers?"}'
```

Evaluation: see [`eval/README.md`](eval/README.md).

## Design constraints worth knowing

- **Loopback only.** The port is bound `127.0.0.1:5681:5678`. The short form `5681:5678`
  publishes on `0.0.0.0` and exposes an automation runtime to the whole LAN.
- **Dedicated instance.** Its own container, volume and port; the other n8n instances on
  the host belong to other projects and are never touched.
- **Cost-controlled.** A US$5 budget with a hard limit. The whole project so far —
  ingestion, every query, every evaluation run — has cost well under a tenth of it.
- **The agent never touches Supabase.** Every schema change is a numbered file in `sql/`
  for a human to run.
- **`N8N_BLOCK_ENV_ACCESS_IN_NODE=false`** is set so nodes can read `SUPABASE_URL`. This
  exposes the whole container environment to any workflow expression. Acceptable on a
  single-user local instance, never on a shared or client one — see the security note in
  `docs/HANDOFF.md`.
