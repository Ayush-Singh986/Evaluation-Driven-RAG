# rag-engine

A RAG pipeline built to be **measured**, not demoed. Four retrieval strategies over the
same corpus, the same embeddings and the same generator, scored on a 100-question
benchmark — so the only variable is retrieval.

n8n orchestrates. Supabase (Postgres + pgvector) stores. OpenAI embeds and generates.

[![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![pgvector](https://img.shields.io/badge/pgvector-4169E1?logo=pgvector&logoColor=white)](https://github.com/pgvector/pgvector)
[![Supabase](https://img.shields.io/badge/Supabase-3FCF8E?logo=supabase&logoColor=white)](https://supabase.com/)
[![OpenAI](https://img.shields.io/badge/OpenAI-412991?logo=openai&logoColor=white)](https://openai.com/)
[![Cohere](https://img.shields.io/badge/Cohere-3952FF?logo=cohere&logoColor=white)](https://cohere.com/)
[![n8n](https://img.shields.io/badge/n8n-EA4B71?logo=n8n&logoColor=white)](https://n8n.io/)
[![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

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
| Faithfulness (n=94) | 0.833 | 0.872 | **0.890** | 0.875 |
| Answer relevancy | 0.645 | 0.677 | 0.693 | **0.713** |
| Context precision | 0.730 | 0.760 | **0.850** | 0.846 |
| Context recall | 0.848 | 0.912 | 0.936 | **0.944** |
| Latency (ms) | **2 243** | 3 094 | 5 340 | 3 344 |
| Cost / query | **US$0.000206** | US$0.000218 | US$0.000878 | US$0.002219 |

![Recall@5 and MRR per pipeline](docs/assets/recall_mrr.svg)

The headline is not that reranking wins. It is that **no pipeline is uniformly
superior** — the LLM reranker wins 4 of 6 quality metrics, Cohere wins answer
relevancy and context recall (and dominates multi-hop questions), hybrid is the best
value without reranking, and naive only wins on cost and latency.

![Quality vs cost](docs/assets/quality_vs_cost.svg) ![Latency vs quality](docs/assets/latency_vs_quality.svg)

## Technologies

| Technology | Purpose |
|------------|---------|
| <img src="docs/assets/supabase-logo.svg" alt="Supabase" width="140"> | PostgreSQL + pgvector database: 92 chunks, 1536-d embeddings, full-text + vector search |
| **OpenAI** | Embeddings (`text-embedding-3-small`), answer generation (`gpt-4o-mini`) and the RAGAS judge |
| **Cohere** | Cross-encoder reranking of the same hybrid candidates (`rerank-v3.5`) |
| **n8n** | Orchestration of ingestion and query workflows in a dedicated, loopback-only container |
| **Docker** | Reproducible runtime for the n8n instance |
| **Python** | Versioned evaluation harness: dataset builders, runners, metrics, reports, charts |

## Architecture

```
question ──► n8n webhook ──► Supabase: vector (pgvector) + full-text, fused by RRF
                                  │
                                  ▼
                20 candidates ──► rerank: gpt-4o-mini  |  Cohere rerank-v3.5
                                  │
                                  ▼
                top-5 context ──► gpt-4o-mini ──► answer + retrieved chunks + per-query cost
```

Retrieval is the only variable: all four pipelines share the same embeddings, the same
top-5 context window and a byte-identical generator prompt.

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

![Recall@5 by question category](docs/assets/by_category.svg)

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
| `evaluation/` | Benchmark framework (datasets, runners, metrics, reports) — the active harness |
| `eval/` | The original 10-question harness, **frozen** — kept so v1 results stay reproducible |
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

## Setup

### Requirements

- **Docker** (Docker Desktop on Windows or equivalent).
- **A Supabase project** (free tier is enough). The project URL is public; the
  **service role key** is a secret — it lives only in the n8n credential, never in the
  repository.
- **API keys**: one OpenAI key (pipeline + judge) and one Cohere key (trial keys
  work and are free, rate-limited to 10 calls/minute).

### 1. Environment variables

Copy `.env.example` to `.env` and fill every value:

```powershell
Copy-Item .env.example .env
```

| Variable | Used by | Notes |
| -------- | ------- | ----- |
| `N8N_ENCRYPTION_KEY` | docker-compose | Encrypts n8n's stored credentials. Generate: `openssl rand -base64 24`. Losing it makes every stored credential unreadable |
| `SUPABASE_URL` | docker-compose | Your project URL, `https://<project-ref>.supabase.co`, no trailing slash |
| `SUPABASE_SERVICE_ROLE_KEY` | n8n credential setup | Not read by docker-compose; you paste it into the n8n Supabase credential in step 4 |
| `COHERE_API_KEY` | docker-compose (workflow 08) | Passed to the Cohere rerank workflow via `$env.COHERE_API_KEY` |
| `OPENAI_API_KEY` | evaluation harness only | A **separate** key from the one in the n8n credential, so the judge can be revoked without touching the pipelines |

### 2. Start n8n

```powershell
docker compose up -d        # n8n on http://127.0.0.1:5681
```

The port is bound to loopback only on purpose — see *Design constraints*.

### 3. Prepare the database

Run `sql/001`, `sql/002` and `sql/003` in the Supabase SQL editor, in order. They
create the `documents` table and the hybrid search function.

### 4. Configure n8n credentials and import the workflows

In the n8n UI (http://127.0.0.1:5681), create two credentials with exactly these
names, because the exported workflows reference them:

| Credential name | Type | Values |
| --------------- | ---- | ------ |
| `Supabase account` | Supabase | Project URL + **service role key** (from step 1) |
| `OpenAI account` | OpenAI API | The OpenAI key for the pipelines (can be the same one you gave the harness, or a different one) |

Then import `workflows/*.json` (n8n → Workflows → Import). Re-map any credentials n8n
marks as missing to the two you created.

### 5. Ingest the corpus

```powershell
curl -X POST http://127.0.0.1:5681/webhook/ingest-nist-csf `
     -H "Content-Type: application/json" -d "{}"
```

Verify with workflow `02` (or `POST /webhook/verify-ingestion`) — the table should
hold 92 chunks.

### 6. Try a query

```powershell
curl -X POST http://127.0.0.1:5681/webhook/query-hybrid `
     -H "Content-Type: application/json" `
     -d '{"question":"What are the four CSF Tiers?"}'
```

### Running the evaluation framework

```powershell
# Create the harness venv once
python -m venv eval\.venv
eval\.venv\Scripts\python -m pip install -r eval\requirements.txt

# Run the 4 pipelines over the 100 questions (or resume an interrupted run)
eval\.venv\Scripts\python -m evaluation.runners.pipelines `
    --dataset benchmark_extended_v2 --pipelines all

# Retrieval metrics (deterministic, free)
eval\.venv\Scripts\python -m evaluation.metrics.retrieval <run_id>

# RAGAS metrics — judge gpt-4o-mini, costs tokens; loads OPENAI_API_KEY from .env
.\evaluation\score.ps1 <run_id> --concurrency 4

# Reports and charts
eval\.venv\Scripts\python -m evaluation.exports.report <run_id>
eval\.venv\Scripts\python -m evaluation.exports.charts <run_id>
```

Full framework documentation: [`evaluation/README.md`](evaluation/README.md).

## Design constraints worth knowing

- **Loopback only.** The port is bound `127.0.0.1:5681:5678`. The short form `5681:5678`
  publishes on `0.0.0.0` and exposes an automation runtime to the whole LAN.
- **Dedicated instance.** Its own container, volume and port; other n8n instances that
  may exist on the host belong to other projects and are never touched.
- **Cost-controlled.** A US$5 budget with a hard limit. The whole project so far —
  ingestion, every query, every evaluation run — has cost about US$2 of it.
- **The agent never touches Supabase.** Every schema change is a numbered file in `sql/`
  for a human to run.
- **`N8N_BLOCK_ENV_ACCESS_IN_NODE=false`** is set so nodes can read `SUPABASE_URL`. This
  exposes the whole container environment to any workflow expression. Acceptable on a
  single-user local instance, never on a shared or client one — see the security note in
  `docs/HANDOFF.md`.

## License

[MIT](LICENSE)
