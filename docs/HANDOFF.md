# Handoff — rag-engine

> Current state between sessions. Overwritten each block: reflects NOW, not history.

---

## Last block completed

**Block 4 — 100-question benchmark, full evaluation, and portfolio report** — 2026-08-02

`benchmark_extended_v2` run **100/100 across all four pipelines** (run
`20260802T142452__benchmark_extended_v2__e21536f`, resumed with `--resume`), scored using
deterministic retrieval (Recall@5/MRR against `relevance_labels_v2.json`) and RAGAS
(`gpt-4o-mini` judge, 7 437 calls, US$1,5647 across 2 sessions), and exported to
`summary.json/csv/md` + 4 SVG charts in `docs/assets/`.

**Benchmark conclusion:** `rerank_llm` wins 4/6 quality metrics (Recall@5 0,785,
MRR 0,810, faithfulness 0,890, context precision 0,850); Cohere wins answer relevancy
and context recall and dominates `multi_hop`; Hybrid offers the best cost/benefit ratio
without reranking; Naive only wins on cost and latency. **No pipeline is universally
superior.** Documentation: `docs/RAG_BENCHMARK_REPORT.md` (full report),
`docs/RESULTS.md` (engineering history + reproducible v1/v2 benchmarks), `README.md`
(Evaluation & Benchmark section).

**Budget: ~US$2,10 of US$5** (US$0,352 for pipelines + US$1,56 for the judge + ~US$0,19 prior costs).

<details><summary>Block 3 (part 2) — Cohere Rerank and comparison of the four pipelines (closed)</summary>

Workflow `08 — Query hybrid + Cohere rerank` (`nXGgOvTwYD0hdvn0`,
`POST /webhook/query-rerank-cohere`). **`rerank-v3.5`** model, verified with a single
call before building anything. **Direct HTTP to `api.cohere.com/v2/rerank`**, not the
native n8n node: that node is an `ai_reranker` sub-node tied to the Vector Store node,
and using it would mean reverting to pure vector retrieval and abandoning the hybrid
approach. The 20 candidates Cohere sees are byte-for-byte identical to those seen by
`gpt-4o-mini`.

| Metric | Naive | Hybrid | + GPT-4o-mini | + Cohere |
| --- | --- | --- | --- | --- |
| Recall@5 | 0,430 | 0,488 | **0,704** | 0,615 |
| MRR | 0,817 | 0,800 | **1,000** | 0,950 |
| Faithfulness (n=8 common) | 0,806 | 0,886 | **0,946** | 0,919 |
| Answer relevancy | 0,823 | 0,814 | 0,821 | **0,825** |
| Context precision | 0,884 | 0,968 | 0,936 | **0,989** |
| Context recall | 0,870 | 0,980 | 0,935 | **1,000** |
| Latency | 3.676 ms | **3.324 ms** | 6.496 ms | 5.286 ms |
| Cost/query | **US$0,000250** | US$0,000269 | US$0,000930 | US$0,002272 |

**The three open issues, resolved:**

1. **The Q2 glossary: Cohere made it worse.** It moved from rank 3 to **2** (0,934
   versus 0,939 for the correct chunk). That chunk *does* define "CSF Tier" and names
   all four, so the relevance cross-encoder is not entirely wrong — but there is no way
   to tell it to "penalize glossary entries." Losing that instruction is the cost of an
   API reranker.
2. **The Q1 GOVERN chunk: Cohere keeps it**, at rank 5 (GPT placed it at rank 3).
   Even so, Q1 Recall@5 is better with Cohere (0,43 vs 0,29).
3. **Recall@5/MRR and RAGAS now point in opposite directions.** GPT wins both
   retrieval metrics measured against human judgments; Cohere wins both LLM-judged
   context metrics, with context recall **1,000**. They do not contradict each other:
   Recall@5 counts manually labeled chunks, while context recall asks whether the
   reference answer is supported. Cohere returns fewer labeled chunks, but denser
   context. For Q6, it scores 0,40 on Recall@5 versus GPT's 1,00, yet still gets 1,00
   on context recall.

**Neither is uniformly better.** GPT finds the chunks a human would identify; Cohere
assembles the context that supports the answer. Cohere is also **faster** (5.286 vs
6.496 ms) despite the network round trip: a cross-encoder pass costs less than
generating a scored list.

**Rate limit found:** Cohere's trial key allows 10 calls/minute. The first run failed
on Q9 and Q10 with HTTP 500. `eval/run_pipelines.py` now throttles this pipeline to one
question every 8 s, **between** calls and never within the measured window.

**Total evaluation cost: US$0,1834** (US$0,1281 for the judge across 520 calls; pipeline
runs US$0,0553, including the 8 questions from the discarded run). Cohere: 13 search
units, billed at zero because this is a trial; cost/query counts them at list price
(US$2,00 / 1000 units) to reflect their production cost accurately.

**Budget: ~US$0,19 of US$5.**

<details><summary>Block 3 part 1 — Rerank with gpt-4o-mini (closed)</summary>

Workflow `06 — Query hybrid + LLM rerank` (`TyNhLESJYL884v9x`,
`POST /webhook/query-rerank-llm`): 20 hybrid candidates, scored in a single listwise
call, top 5 sent to the generator. Retrieval is identical to
workflow 04.

Complete harness in `eval/`: 10 questions, ground truth manually built from the 92
indexed chunks, deterministic Recall@5 and MRR, and RAGAS with `gpt-4o-mini` as judge.
**Full comparison table and analysis in `docs/RESULTS.md`.**

| Metric | Naive | Hybrid | + LLM rerank |
| --- | --- | --- | --- |
| Recall@5 | 0,430 | 0,488 | **0,704** |
| MRR | 0,817 | 0,800 | **1,000** |
| Faithfulness (n=8 common) | 0,806 | 0,886 | **0,946** |
| Answer relevancy | 0,823 | 0,814 | 0,821 |
| Context precision | 0,884 | **0,968** | 0,936 |
| Context recall | 0,870 | **0,980** | 0,935 |
| Latency | 3.676 ms | **3.324 ms** | 6.496 ms |
| Cost/query | **US$0,000250** | US$0,000269 | US$0,000930 |

**The reranker did not rank in its first version.** When asked for the list "sorted by
descending score," the model copied the input order (10-9-8-7-6 straight down, even
with the list reversed). This was fixed by requesting scores in input order and sorting
locally. The `candidateOrder` knob remains as a regression test.

**What improved:** Recall@5 +64 % over the baseline, MRR 1,000 (the rank-1 chunk was
always relevant across all 10 questions), and steadily increasing faithfulness.

**What got worse:** the hybrid approach slightly reduces MRR (0,800 vs 0,817). The
reranker also **loses to Hybrid** on both RAGAS context metrics (precision 0,936 vs
0,968; recall 0,935 vs 0,980): it optimizes for the answer-bearing chunk and sometimes
sacrifices breadth. **Answer relevancy is flat** (0,823 / 0,814 / 0,821) — better
retrieval did not change what the generator said, only how well-grounded it was.

**Actual evaluation cost: US$0,1105** (US$0,0960 for the judge, with 448.809 prompt
tokens, 47.665 completion tokens, and 390 calls; pipeline runs US$0,0145). Previous
estimate: ~US$0,16.

**Open limitations:** the judge is the same model used for generation (a lenient
judge); faithfulness failed with `IncompleteOutputException` for 4 of 30 pairs (Q8 in
all three, Q10 in the reranker), so the average is reported over the 8 questions common
to all; 10 questions is a small sample; the Q2 glossary chunk **remains** at rank 3
after reranking.

</details>

<details><summary>Block 2 — Hybrid search (closed)</summary>

`match_documents_hybrid` merges the vector and lexical lists using Reciprocal Rank
Fusion. Workflow `04 — Query hybrid` (`KSIgY2wCdJuTNwRb`), webhook
`POST /webhook/query-hybrid`. Same prompt, model, temperature, and top-k as the
baseline: retrieval is the only change. Full table in
`docs/RESULTS.md`.

**The first attempt (`sql/002`) performed worse than the baseline.**
`websearch_to_tsquery` joins terms with AND; question 2 became a conjunction of nine
lexemes that matched **only one** of the 92 chunks. RRF merged a list of 1 with a list
of 30; that row received `1/61` for being first in its list, and a glossary chunk took
rank 1. `sql/003` rebuilds the tsquery using OR (`rag_or_tsquery`) and leaves precision
to `ts_rank`. Lexical rows retrieved: **1 → 90** (Q2) and **86** (Q1), out of 92.

**What it fixed:** the table-of-contents line disappeared from Q2's top 5. It ranked
second in the vector results; lexical search pushed it down because a three-line
heading has low lexeme density, and fusion dropped it from the top results.

**What it did not fix, and this needs to be said:** Q1 got worse. The two GOVERN-specific
chunks dropped out and were replaced by generic cover-page text that scores highly for
"NIST Cybersecurity Framework" — words shared throughout the document. The answer is
still correct, but poorer. And in Q2, the glossary chunk holds at rank 3: it legitimately
ranks first by `ts_rank` without being an answer.

**This is the case the reranker must solve (Block 3).** RRF only reorders what the two
retrievers have already returned; it has no notion of whether a passage *answers* the
question. The Q2 glossary and Q1 dilution are the concrete benchmarks against which
Block 3 is measured.

`05 — Retrieval diagnostic` (`AvoKxi2Ix2UA8aH1`,
`POST /webhook/retrieval-diagnostic`) was also added: it runs retrieval only, without
generation, and reports how many rows each retriever contributed. It costs one
embedding per query.

</details>

<details><summary>Block 1c — Naive baseline (closed)</summary>

Full query flow: question → embedding → `match_documents` (pure cosine similarity) →
`gpt-4o-mini` → cited answer. Workflow `03 — Query naive (baseline)`
(`QVR7yfhAQ2ib7Le9`), webhook `POST /webhook/query-naive`, active.

Two real questions about the CSF, both answered correctly with citations to the
document. Full evidence — retrieved chunks with their similarity scores, answers, and
tokens — is in **`docs/RESULTS.md`**. Block cost: **US$0,00057** (actual, not estimated,
tokens: generation uses a raw HTTP Request so the response includes `usage`).

The baseline already exposes its own limitation: for question 2, rank 2 is a
table-of-contents line. Cosine similarity cannot distinguish a heading from a
definition. That is the score to beat.

</details>

<details><summary>Block 1b — Ingestion (closed)</summary>

Corpus in Supabase: **92 chunks** from `NIST.CSWP.29.pdf`, with 1536-dimensional
embeddings.

| Metric                        | Value                    |
| ----------------------------- | ------------------------ |
| Text extracted from PDF       | 68.370 characters        |
| Chunks inserted               | **92**                   |
| Characters per chunk          | min 169 · mean 812 · max 1000 |
| Total stored                  | 74.732 characters (includes 150-character overlap) |
| Embedding dimensions          | 1536                     |

Example chunk (row 2), with its metadata:

```
"The NIST Cybersecurity Framework (CSF) 2.0 / NIST CSWP 29 / February 26, 2024 /
 Abstract — The NIST Cybersecurity Framework (CSF) 2.0 provides guidance to industry,
 government agencies, and other organizations to manage cybersecurity risks..."

metadata: { source: "NIST.CSWP.29.pdf",
            title:  "NIST Cybersecurity Framework 2.0",
            loc:    { lines: { from: 7, to: 23 } },
            blobType: "text/plain" }
```

### Cost

Embeddings `text-embedding-3-small`, US$0,020 per 1M tokens.

| Item                                 | Characters | Tokens (est.) | Cost (est.) |
| ------------------------------------- | ---------- | ------------- | ------------ |
| Successful ingestion (92 chunks)     | 74.732     | ~18.700       | ~US$0,00037  |
| Two failed attempts (374 fragments)  | ~37.000    | ~9.300        | ~US$0,00019  |
| **Block total**                       |            | **~28.000**   | **~US$0,0006** |

Tokens estimated at 4 characters/token: the embeddings API does not return `usage`
through the n8n node. The actual cost is less than one-thousandth of the budget.

### Workflows (all active, in `workflows/` in the repo)

| n8n ID             | Name                      | Webhook                     |
| ------------------ | ------------------------- | --------------------------- |
| `Vb7fosuahw69zcvD` | 01 — Ingest NIST CSF 2.0  | `POST /webhook/ingest-nist-csf` |
| `W0mkQCsamYoyEy7x` | 02 — Verify ingestion     | `POST /webhook/verify-ingestion` |
| (reset)            | 00 — Reset documents table| `POST /webhook/reset-documents` |

`00` empties the table; it exists so ingestion can be repeated without duplicating
chunks.

### Four issues resolved along the way

1. **`Read PDF` was blocked.** n8n restricts disk access with an allowlist. The variable
   is `N8N_RESTRICT_FILE_ACCESS_TO` (I first tried `N8N_ALLOWED_FILESYSTEM_PATHS`, which
   does not exist). It is set to `/data/docs` — a narrow allowlist that keeps the
   protection enabled.
2. **`dataType: "text"` is not supported** by the Default Data Loader: it only accepts
   `json` or `binary`. With the invalid value, it fell back to the default mode
   (`allInputData`) and split the item by lines → 187 fragments averaging 99 characters.
   The correct configuration is `dataType: json` + `jsonMode: expressionData` +
   `jsonData: {{ $json.text }}`.
3. **The task runner timed out after 300 s.** The read node ran once **per chunk**
   (187 times), reading the entire table each time, with 1536 floats per row. This is
   fixed by setting `executeOnce: true` on that node.
4. **`executeOnce` on the Code node** limits it to the first item, so it reported
   `rowCount: 1` with 92 rows in the table. Use it only on the read node, never on the
   aggregation node.

Also: **`DELETE` does not reset the `bigserial`**, so `max(id)` stopped working as a
count after the first reset. Count rows using `returnAll` + `rows.length`.

</details>

---

## Current state

- ✅ Dedicated n8n instance at `127.0.0.1:5681`, isolated (its own container, volume,
  and port).
- ✅ `documents` table has 92 clean rows. No duplicates: it was reset before the
  successful run.
- ✅ **100-question benchmark completed and scored** (run
  `20260802T142452__benchmark_extended_v2__e21536f`): 4 pipelines × 100 questions, 0
  failures; retrieval (Recall@5/MRR) and RAGAS (4 metrics, n≥94) are in
  `metrics_retrieval.json` and `metrics_ragas.json`.
- ✅ **Reports generated**: `summary.json`/`summary.csv`/`summary.md` in the run
  directory; dependency-free SVG charts in `docs/assets/` (generator:
  `evaluation/exports/charts.py`).
- ✅ **Portfolio documentation**: `docs/RAG_BENCHMARK_REPORT.md` (technical report),
  `docs/RESULTS.md` (history + reproducible v1/v2 benchmarks), `README.md`
  (Evaluation & Benchmark).
- ✅ `sql/001`, `002`, and `003` applied in Supabase by the user.
- ✅ Evaluation harness in `eval/`, with its own venv and credentials.
- ✅ OpenAI budget: **~US$2,10 of US$5 spent** (US$0,352 for the benchmark + US$1,56
  for the RAGAS judge + ~US$0,19 prior costs + ~US$0,02 for tests).
- ✅ **Pre-publication security audit (2026-08-02)**: scanned all 24 commits in the
  full history — `.env` was never tracked, and there were no matches for `sk-`, JWT
  `eyJ...`, or the actual Supabase project ref. Workflows resolve `SUPABASE_URL` via
  `$env` and contain no embedded keys. Two fixes applied: faithfulness marked `(n=94)`
  in the `README.md` table (it was already marked in `RESULTS.md` and the report), and
  the secret-detection regex in CI and `PREPUBLISH_CHECKLIST.md` expanded to cover the
  project's actual formats (`sk-proj-...` and JWT), which the previous pattern missed.

### Rerun the benchmark

```powershell
python -m evaluation.runners.pipelines --dataset benchmark_extended_v2 --pipelines all
python -m evaluation.metrics.retrieval <run_id>
.\evaluation\score.ps1 <run_id> --concurrency 4
python -m evaluation.exports.report <run_id>
python -m evaluation.exports.charts <run_id>
```

Results: `evaluation/reports/<run_id>/`. To complete an interrupted run:
`python -m evaluation.runners.pipelines --resume <run_id> --dataset benchmark_extended_v2`.

## Security note — evaluation harness credential

`evaluation/` uses an `OPENAI_API_KEY` **separate** from the one in the n8n credential,
so the judge can be revoked without affecting the pipeline. It exists only in
`.env` (gitignored).

**The developer's environment may contain an `OPENAI_API_KEY` from another project.**
Without protection, the harness would have silently used that environment key and
charged it, producing identical results while giving the false impression that
credential separation worked. Therefore, `evaluation/score.ps1` **overwrites** the
variable with the value from `.env` and sets `RAG_ENGINE_EVAL_KEY_SOURCE=dotenv`, while
`metrics/ragas_scorer.py` refuses to run without that marker. Calling the scorer
directly aborts with a message explaining why.

## Security note — `N8N_BLOCK_ENV_ACCESS_IN_NODE=false`

This instance allows nodes to read `$env`. It was enabled because n8n's Supabase node
does not expose RPC: hybrid search uses an HTTP Request, and the project URL needs to
come from somewhere, so it is provided as `SUPABASE_URL` in the container environment.

**The cost:** any expression in any workflow can read the container's **entire**
`environment` block, including `N8N_ENCRYPTION_KEY`. With that key and a copy of the
volume, every stored credential can be decrypted.

This is acceptable **here and only here**: a local, dedicated, single-user instance
with no third-party access, bound to loopback. **This is not a pattern for a client
instance** or any instance where someone else can create or edit workflows. In a
shared environment, the alternative is to enter the literal URL in the node or put it
in a Header Auth credential, and keep the environment variable blocked.

## Next steps

**The project is complete within its current scope.** The 100-question benchmark has
been run, scored, documented, and made reproducible. Optional next steps, in order of
value if work resumes:

1. **A stronger judge** (from a different model family than `gpt-4o-mini`) for RAGAS:
   this is the harness's biggest weakness — the judge is also the generator in three
   of the four pipelines.
2. **The other two PDFs in the corpus** (`NIST.SP.1299.pdf`, `_10-K-2025-As-Filed.pdf`):
   the 10-K would test chunking against financial tables. This requires re-ingestion
   and regenerating the chunk registry (which invalidates the labels).
3. **Scale the benchmark to another corpus** to test whether the result
   "GPT has better retrieval, Cohere has better context" generalizes beyond a single
   92-chunk document.
4. **Production pipeline** based on the benchmark winner (`rerank_llm`): serve with
   query caching and store the best candidate as a reference endpoint.

## Harness fix — runner stalled on rerank_cohere Q75 (2026-08-02)

**Symptom:** the `benchmark_extended_v2` run advanced through rerank_cohere Q74, then
stopped writing anything for >20 min. The run had no `manifest.json`, and `--resume`
could not continue it.

**Diagnosis (evidence, not assumption):** n8n recorded the Q75 execution as
**successful** 11 s after the last write to `runs.json`, and **there was never a
second execution** — meaning the runner was not waiting on the network (a 180 s timeout
would have retried, and n8n would have created another execution). The only blocking
point between receiving the response and persisting it was synchronous `print()`: when
stdout is a pipe with no active reader (console/IDE), the 64 KB buffer fills and
`print()` blocks the main thread indefinitely. The console had frozen around rerank_llm
Q77 (~100 KB of accumulated output), while the process remained alive and silently ran
cohere Q1–Q75.

**Change (only `evaluation/runners/pipelines.py`; no changes to pipelines, prompts, or
dataset):**

1. **Console output in a worker thread** (queue + daemon): stdout can no longer freeze
   the run. Persistence writes **before** printing, so a stuck terminal never loses a
   paid result.
2. **Atomic persistence**: `runs.json` is written via `.tmp` + `os.replace`; a write
   failure is reported but does not kill the run.
3. **Robust `--resume`**: rebuilds the missing `manifest.json` from the directory name
   and `runs.json` (sets `resumed: true`), validates that `--dataset` matches the run,
   preserves completed pairs (does not rerun them), and respects the throttle when
   resuming.
4. **Broader exception handling**: `OSError`/`TimeoutError`/`HTTPError`/`JSONDecodeError`
   are retried; any other failure is recorded as `FAILED` and the run continues instead
   of exiting with a traceback.
5. **Timeout reduced from 180 s to 90 s** and a message is printed for each retry
   attempt (a dead webhook is reported in ~5 min, visibly rather than silently).
6. **`os._exit(0)` at the end of `main()`**: CPython flushes `sys.stdout` during
   shutdown, and a stuck stdout would block that flush — the run would finish but the
   process would never exit. With a direct exit, a full pipe only loses the final
   console line, never data.

**Validation:** unit test of `Console` with a full pipe (800 KB queued without blocking
the main thread), exit path with stuck stdout (exit 0), and a real run of 5 questions
× 4 pipelines with no stdout reader (exit 0 in 112 s, 5×4 succeeded with a manifest).
The historical `e21536f` run was **resumed** with `--resume` and completed 100/100
across all four pipelines (Q95 Cohere needed one retry after a 90 s timeout; 0 failed
questions). Cost of fix testing: ~US$0,02.

Possible follow-up work, if resumed, in order of value:

1. **A stronger judge.** This is the harness's biggest weakness: `gpt-4o-mini` scores
   its own output. Repeating the evaluation with a judge from another model family
   would change confidence in faithfulness more than any retrieval improvement.
2. **A better test case than the Q2 glossary.** No reranker pushed it down, probably
   because the chunk *is* partially relevant. A lexically similar but factually useless
   passage is needed for the test to discriminate. (v2 already includes related cases:
   `adversarial_retrieval` with 15 questions and `negative` with 10.)
3. **The other two PDFs in the corpus** (`NIST.SP.1299.pdf`, `_10-K-2025-As-Filed.pdf`),
   which have not yet been processed. The 10-K in particular would test chunking
   against financial tables, which are very different from normative prose.

The benchmark is set: the reranker must push the Q2 glossary chunk down from rank 3
and return both GOVERN chunks to the top 5 for Q1.
