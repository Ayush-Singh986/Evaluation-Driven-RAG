# Results — retrieval strategies

Same corpus (92 chunks of `NIST.CSWP.29.pdf`), same generator (`gpt-4o-mini`,
temperature 0), same top-k (5). Only retrieval changes between strategies.

The sections below are the engineering history — what was built, what failed, what
was fixed. The quantitative comparison no longer lives here by hand: it is produced
by two reproducible, versioned benchmarks (see
[Benchmarks reproducibles](#benchmarks-reproducibles) at the bottom), and the full
analysis of the 100-question benchmark is in
[`RAG_BENCHMARK_REPORT.md`](RAG_BENCHMARK_REPORT.md).

---

## Naive — pure vector similarity

`match_documents` orders by cosine distance and nothing else. Workflow
`03 — Query naive (baseline)`, `POST /webhook/query-naive`.

### Q1 — "What are the six Functions of the CSF 2.0, and what does the Govern Function add?"

Answer: correct. Lists GOVERN / IDENTIFY / PROTECT / DETECT / RESPOND / RECOVER with
their Core definitions, and explains that GOVERN informs and prioritizes the other five
within enterprise risk management. Cites `[1][2][5]`.

| Rank | Similarity | Lines     | What it is                          |
| ---- | ---------- | --------- | ----------------------------------- |
| 1    | 0.649      | 267–281   | Fig. 2, CSF Functions               |
| 2    | 0.592      | 189–203   | Introduction to the CSF Core        |
| 3    | 0.592      | 220–234   | Improvement outcomes                |
| 4    | 0.589      | 623–637   | Appendix A, GOVERN (GV)             |
| 5    | 0.585      | 202–215   | GOVERN in the Function list         |

Tokens 1178 in / 243 out → **US$0.000322**.

### Q2 — "What are the four CSF Tiers, and what characterizes Tier 1 (Partial)?"

Answer: correct. Partial / Risk Informed / Repeatable / Adaptive, plus the five ad hoc
governance traits of Tier 1. Cites `[1]`.

| Rank | Similarity | Lines     | What it is                          |
| ---- | ---------- | --------- | ----------------------------------- |
| 1    | 0.777      | 916–940   | Appendix B, CSF Tiers table         |
| 2    | 0.761      | 68–70     | **Table of contents line for Fig. 4** |
| 3    | 0.743      | 356–361   | Sec. 3, what the Tiers characterize |
| 4    | 0.720      | 363–378   | Fig. 4 and Tier selection           |
| 5    | 0.711      | 999–1023  | Tier table rows                     |

Tokens 980 in / 161 out → **US$0.000244**.

### What the baseline already shows

Rank 2 of Q2 is a table-of-contents entry — a string that repeats the query's wording
and carries no content. Pure cosine similarity cannot tell a heading from a definition,
so a fifth of the context window went to a page number. This is the specific failure
hybrid search and reranking exist to fix, and it is the number to beat.

Combined cost of the block: **US$0.00057**.

---

## Hybrid — vector + full-text, fused by RRF

`match_documents_hybrid` (`sql/003_fts_or_query.sql`). Workflow
`04 — Query hybrid`, `POST /webhook/query-hybrid`. Same prompt byte-for-byte, same
model, same temperature, same top-k as the baseline — retrieval is the only variable.

### The first attempt failed, and how

`sql/002` built the tsquery with `websearch_to_tsquery`, which joins bare terms with
**AND**. Q2 became a nine-lexeme conjunction that exactly **one** chunk of 92 satisfied.
RRF then fused a one-row list against a thirty-row list: that lone row was first in its
list, scored `1/(60+1) = 0.0164`, and outranked everything the vector list could offer.
A glossary page took rank 1 and hybrid search came out **worse than the baseline**.

`sql/003` rebuilds the query with **OR** (`rag_or_tsquery`) and leaves precision to
`ts_rank`, which already scores by how many query lexemes a chunk contains and how
densely. Lexical rows retrieved, before and after:

| Question | Lexical hits, `002` (AND) | Lexical hits, `003` (OR) | Corpus |
| -------- | ------------------------- | ------------------------ | ------ |
| Q1       | —                         | 86                       | 92     |
| Q2       | **1**                     | **90**                   | 92     |

Both retrievers now see essentially the whole corpus, and every fused row is found by
both — `vectorOnly` is 6 and 2, `lexicalOnly` is 0. Membership is no longer selective;
**ordering** is what the lexical side contributes. The `candidate_count` cap (30 in
production) is what actually prunes. Measured with workflow `05 — Retrieval diagnostic`,
which runs retrieval without generation, so inspecting candidate lists costs one
embedding.

### Q2 side by side — the case that motivated all of this

| Rank | Naive (vector only) | Hybrid RRF (`003`) |
| ---- | ------------------- | ------------------ |
| 1 | Appendix B, CSF Tiers table ✅ | Appendix B, CSF Tiers table ✅ *(v1, t2)* |
| 2 | **Table-of-contents line, Fig. 4** ❌ | Sec. 3, what the Tiers characterize ✅ *(v3, t3)* |
| 3 | Sec. 3, what the Tiers characterize ✅ | Glossary / Quick Start Guide ❌ *(v7, t1)* |
| 4 | Fig. 4 and Tier selection ✅ | Fig. 4 and Tier selection ✅ *(v4, t4)* |
| 5 | Tier table rows ✅ | CSF Organizational Profiles ➖ *(v6, t5)* |

*(v = position in the vector list, t = position in the text list.)*

**The table-of-contents line is gone.** It sat at vector position 2 and the lexical
retriever ranked it far down — a three-line heading has almost no lexeme density — so
fusion pushed it out of the top 5 entirely. That is exactly the failure hybrid search is
supposed to fix, and it fixed it.

What did not get fixed: the glossary chunk still lands at rank 3, because it is genuinely
top-1 by `ts_rank` (it repeats "CSF", "cybersecurity", "risk" at high density) while
being an alphabetical definition list, not an answer. And rank 5 traded the Tier table's
own rows for a passage about Organizational Profiles. Both answers stayed correct; the
context window is cleaner than the baseline's but not clean.

Cost: **US$0.000248** (Q2), **US$0.000283** (Q1) — includes the query embedding, which
the baseline folded into the vector-store node and could not measure.

### Q1 side by side

| Rank | Naive (vector only) | Hybrid RRF (`003`) |
| ---- | ------------------- | ------------------ |
| 1 | Fig. 2, CSF Functions ✅ | Fig. 2, CSF Functions ✅ |
| 2 | Introduction to the CSF Core ✅ | Introduction to the CSF Core ✅ |
| 3 | Improvement outcomes ➖ | Improvement outcomes ➖ |
| 4 | **Appendix A, GOVERN (GV) definitions** ✅ | Abstract ➖ |
| 5 | GOVERN in the Function list ✅ | CSF Overview ➖ |

Q1 got **worse**, and it is worth being precise about why. Both GOVERN-specific chunks
dropped out; their replacements are generic front-matter that scores well lexically on
"NIST Cybersecurity Framework" — wording every chunk in the document shares. The answer
is still correct but visibly thinner on what GOVERN adds, where the baseline quoted the
Core definitions.

### Reading of the block

Hybrid is not a uniform win: it fixed Q2's structural noise and diluted Q1's specificity.
RRF only reorders what the two retrievers surface — it has no notion of whether a passage
*answers* the question. That judgement is a reranker's, and it is the block that follows.

---

## Hybrid + LLM rerank

Workflow `06`, `POST /webhook/query-rerank-llm`. Retrieval is identical to workflow 04
(`candidate_count` 30); the hybrid returns 20 candidates instead of 5, `gpt-4o-mini`
scores all 20 in one listwise call, and the top 5 go to the generator.

### The first version was not reranking at all

Asked for a JSON list *sorted by score descending*, the model returned 10, 9, 8, 7, 6
straight down the input. It looked perfect because it matched the RRF order. Reversing
the presentation order of the 20 candidates settled it:

| Presentation | Top-5 returned |
| ------------ | -------------- |
| RRF order | `ord` 1,2,3,4,5 — scores 10,9,8,7,6 |
| Reversed | `ord` 1,2,3,4,5 — scores 10,9,8,7,6, i.e. **the five worst RRF candidates** |

It was copying position, not reading content. Asking for a list "sorted descending"
couples generation order to rank order, and the model resolves that by anchoring on the
input. The fix is to request scores **in input order** and sort locally. After it,
reversing the presentation recovers the same passages — top-3 identical on Q2, 4 of 5 on
Q1. The `candidateOrder` knob that exposed this stays in the workflow as a regression
test.

**Residual limitation:** on an integer 0–10 scale `gpt-4o-mini` ties heavily — on Q1 the
whole top 5 scored 8. Selection is content-driven, but the order *within* the top 5 is
decided by the RRF tie-break, not by the reranker.

---

## Hybrid + Cohere rerank

Workflow `08`, `POST /webhook/query-rerank-cohere`. Model **`rerank-v3.5`**, Cohere's
current rerank model, verified with a single call before anything was built.

### Direct HTTP, not the native n8n node

n8n ships a `Cohere Reranker` node, and it is the wrong tool here. It is an `ai_reranker`
sub-node: it attaches to a Vector Store node and reranks what *that node* retrieved. This
pipeline does not retrieve through the Vector Store node — it calls the
`match_documents_hybrid` RPC, because the RRF fusion lives in Postgres. Using the native
node would mean reverting to pure vector retrieval and abandoning hybrid search, which is
precisely the thing being held constant.

With a direct `POST https://api.cohere.com/v2/rerank`, the 20 candidates Cohere scores
are byte-identical to the ones `gpt-4o-mini` scored in workflow 06. The reranker is the
only variable. The key comes from `$env.COHERE_API_KEY`, on the same footing as
`SUPABASE_URL`.

### Trial keys are rate limited to 10 calls/minute

The first full run failed on Q9 and Q10 with HTTP 500 from n8n, which turned out to be
Cohere returning a rate-limit error: a trial key allows 10 API calls per minute, and two
verification calls plus eight questions exhausted it. `eval/run_pipelines.py` now throttles
this pipeline to one question every 8 seconds. The pause sits *between* calls, never
inside the measured window, so the latency figures stay comparable.

---

## Benchmarks reproducibles

The comparison tables below are generated from versioned runs under
`evaluation/reports/`, never hand-edited. Each run has its own directory with
`runs.json` (per-question raw data), `manifest.json` (provenance), `summary.json` /
`summary.csv` / `summary.md` (aggregates), and the charts live in `docs/assets/`.

### v1 — benchmark inicial, 10 preguntas

First measurement of the four pipelines (Q1–Q10). Runs:
`evaluation/reports/20260802T133911__benchmark_v1__0fe0aed` (three pipelines) and
`20260802T134357__benchmark_v1__b2f8321` (includes Cohere). Question set, reference
answers and hand-marked chunks: `eval/ground_truth.json`.

| Metric | Naive | Hybrid | + GPT-4o-mini rerank | + Cohere rerank |
| ------ | ----- | ------ | -------------------- | --------------- |
| **Recall@5** | 0.430 | 0.488 | **0.704** | 0.615 |
| **MRR** | 0.817 | 0.800 | **1.000** | 0.950 |
| **Faithfulness** *(n=8 common)* | 0.806 | 0.886 | **0.946** | 0.919 |
| **Answer relevancy** | 0.823 | 0.814 | 0.821 | **0.825** |
| **Context precision** | 0.884 | 0.968 | 0.936 | **0.989** |
| **Context recall** | 0.870 | 0.980 | 0.935 | **1.000** |
| **Latency** | 3 676 ms | **3 324 ms** | 6 496 ms | 5 286 ms |
| **Cost / query** | **US$0.000250** | US$0.000269 | US$0.000930 | US$0.002272 |

Findings that v2 later confirmed or corrected:

- **The LLM reranker won both hand-scored retrieval metrics** (Recall@5 0.704, MRR
  1.000); v2 confirms the order GPT > Cohere > hybrid > naive.
- **Answer relevancy never moved** (0.823–0.825). v2 shows it does move a little
  (0.645 → 0.713) but it stays the flattest metric in the table.
- **Cohere won both RAGAS context metrics** (precision 0.989, recall 1.000). v2
  corrects the pattern: Cohere keeps only context recall and answer relevancy, and
  loses context precision.
- **Neither reranker dislodged the Q2 glossary chunk from the top 3** — still
  unsolved in v2; the `adversarial_retrieval` category of v2 was born from this case.

Evaluation cost: US$0.1834 (judge US$0.1281 in 520 calls + pipeline runs US$0.0553).

### v2 — benchmark extendido, 100 preguntas

Run: `evaluation/reports/20260802T142452__benchmark_extended_v2__e21536f`, dataset
`benchmark_extended_v2` (Q1–Q100, 7 categories, 3 difficulties). Retrieval metrics
scored against `relevance_labels_v2.json`; RAGAS judged by `gpt-4o-mini`.

| Metric | Naive | Hybrid | + GPT-4o-mini rerank | + Cohere rerank |
| ------ | ----- | ------ | -------------------- | --------------- |
| **Recall@5** | 0.590 | 0.658 | **0.785** | 0.764 |
| **MRR** | 0.597 | 0.668 | **0.810** | 0.744 |
| **Faithfulness** *(n=94 common)* | 0.833 | 0.872 | **0.890** | 0.875 |
| **Answer relevancy** | 0.645 | 0.677 | 0.693 | **0.713** |
| **Context precision** | 0.730 | 0.760 | **0.850** | 0.846 |
| **Context recall** | 0.848 | 0.912 | 0.936 | **0.944** |
| **Latency (ms)** | **2 243** | 3 094 | 5 340 | 3 344 |
| **Cost / query** | **US$0.000206** | US$0.000218 | US$0.000878 | US$0.002219 |

Full analysis — winners, category breakdowns, cost/quality, limitations:
**[`RAG_BENCHMARK_REPORT.md`](RAG_BENCHMARK_REPORT.md)**, with charts in
`docs/assets/`.

### How to reproduce

```powershell
# 1) Run the four pipelines over the 100 questions (or resume an interrupted run)
python -m evaluation.runners.pipelines --dataset benchmark_extended_v2 --pipelines all

# 2) Deterministic retrieval metrics (Recall@5, MRR)
python -m evaluation.metrics.retrieval <run_id>

# 3) RAGAS metrics (judge gpt-4o-mini; refills incomplete pairs)
.\evaluation\score.ps1 <run_id> --concurrency 4

# 4) Reports (summary.json / summary.csv / summary.md)
python -m evaluation.exports.report <run_id>

# 5) Charts (dependency-free SVG)
python -m evaluation.exports.charts <run_id>
```

Every number above is the output of a run, not a transcription of one.
