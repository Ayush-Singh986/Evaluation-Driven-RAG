# CLAUDE.md — rag-engine

Context an agent needs before touching this repository.

## What this is

A production-shaped RAG pipeline: n8n orchestrates ingestion and querying, Supabase
(Postgres + pgvector) stores chunks and embeddings, OpenAI provides embeddings and
generation. The deliverable is a measured comparison — naive vs hybrid vs reranked —
not just a working demo.

## Hard constraints

1. **This repository is standalone.** No relationship to `C:\AI-Job-Hunter`,
   `Portafolio-Publico`, or any other project on this machine. Never read from or
   write to anything outside `C:\rag-engine`.
2. **n8n runs on a dedicated instance.** `rag-n8n` on `127.0.0.1:5681`, its own volume
   `rag-n8n-data`. The other n8n containers on this machine (5678 leads, 5679
   AI-Automations, 5680) belong to other projects and are never reused or restarted.
3. **The port binding is loopback-only, on purpose.** `127.0.0.1:5681:5678`, never
   `5681:5678` — the short form publishes on `0.0.0.0` and exposes an automation
   runtime to the whole LAN.
4. **OpenAI budget is US$5 with a hard limit set.** Every run is cost-controlled:
   embeddings use `text-embedding-3-small`, generation uses `gpt-4o-mini`, and only
   `NIST.CSWP.29.pdf` is processed unless the user says otherwise.
5. **`docs-prueba/` is read-only source material.** Mounted into the container as `:ro`.
   Never modify, rename, or reprocess those PDFs.
6. **The agent has no Supabase access.** Anything requiring SQL execution or
   credentials stops and hands the exact statements to the user.

## Layout

| Path              | Holds                                                      |
| ----------------- | ---------------------------------------------------------- |
| `docker-compose.yml` | The dedicated n8n instance                              |
| `docs-prueba/`    | Source PDFs (read-only)                                    |
| `sql/`            | Statements the user runs in Supabase, in application order |
| `workflows/`      | Exported n8n workflow JSON, so the pipeline is reviewable  |
| `eval/`           | Python RAGAS harness — its own venv, never touches n8n     |
| `docs/HANDOFF.md` | Current state, last block closed, next step                |

## Corpus

`docs-prueba/NIST.CSWP.29.pdf` — NIST Cybersecurity Framework 2.0, 1.5 MB. The
smallest of the three, chosen to control embedding cost. The other two
(`NIST.SP.1299.pdf`, `_10-K-2025-As-Filed.pdf`) stay unprocessed.

## Conventions

- Commits: Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`).
- Chunking: 1000 characters, 150 overlap.
- Embeddings: `text-embedding-3-small`, 1536 dimensions — the width is pinned in the
  `documents.embedding` column and a mismatch fails every insert.
- SQL the user must run lives in `sql/`, numbered, and is never executed by the agent.
