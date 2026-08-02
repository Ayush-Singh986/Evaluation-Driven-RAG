# rag-engine

A RAG pipeline built to be **measured**, not demoed. Four retrieval strategies over the
same corpus, the same embeddings and the same generator, scored on the same ten
questions — so the only variable is retrieval.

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
| Recall@5 | 0.430 | 0.488 | **0.704** | 0.615 |
| MRR | 0.817 | 0.800 | **1.000** | 0.950 |
| Faithfulness | 0.806 | 0.886 | **0.946** | 0.919 |
| Answer relevancy | 0.823 | 0.814 | 0.821 | **0.825** |
| Context precision | 0.884 | 0.968 | 0.936 | **0.989** |
| Context recall | 0.870 | 0.980 | 0.935 | **1.000** |
| Latency | 3 676 ms | **3 324 ms** | 6 496 ms | 5 286 ms |
| Cost / query | **US$0.000250** | US$0.000269 | US$0.000930 | US$0.002272 |

The headline is not that reranking wins. It is that **answer relevancy never moved** —
0.823 to 0.825 across a 4× spread in retrieval quality and a 9× spread in cost. Better
retrieval bought grounding, not correctness.

Results, method and the failures found along the way: **[`docs/RESULTS.md`](docs/RESULTS.md)**.
Current state and next step: **[`docs/HANDOFF.md`](docs/HANDOFF.md)**.

## Layout

| Path | Holds |
| ---- | ----- |
| `docker-compose.yml` | The dedicated n8n instance |
| `docs-prueba/` | Source PDFs, mounted read-only |
| `sql/` | Statements to run in Supabase, numbered, in application order |
| `workflows/` | Exported n8n workflow JSON, so the pipeline is reviewable |
| `eval/` | Python evaluation harness — its own venv and its own credential |
| `docs/` | `RESULTS.md` (the measurements) and `HANDOFF.md` (state) |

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
