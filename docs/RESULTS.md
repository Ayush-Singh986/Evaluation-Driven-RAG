# Results — retrieval strategies

Same corpus (92 chunks of `NIST.CSWP.29.pdf`), same generator (`gpt-4o-mini`,
temperature 0), same top-k (5). Only retrieval changes between strategies.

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

## Full comparison — 10 questions, 4 pipelines

Question set, reference answers and hand-marked relevant chunks: `eval/ground_truth.json`.
Retrieval metrics are deterministic; the RAGAS metrics are judged by `gpt-4o-mini`.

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

Faithfulness is reported over the 8 questions scored in **all four** pipelines. Scored on
its own full set, Cohere reaches 0.936 across 10 of 10 — it was the only pipeline where
the judge never truncated.

Cohere cost is at **list price**, US$2.00 per 1000 search units, one unit per query. The
trial key bills nothing, so no money actually changed hands; reporting it as free would
misstate what the pipeline costs in production.

### What improved

**Reranking wins retrieval outright.** Recall@5 rises 64 % over the baseline (0.430 →
0.704) and **MRR reaches 1.000** — across all ten questions, the chunk at rank 1 was
always a relevant one. Faithfulness climbs monotonically, 0.806 → 0.886 → 0.946: better
context produces answers that stay closer to it.

**Hybrid's gain is real but small.** +0.058 Recall@5 over naive, and it is the *fastest*
pipeline — full-text scoring in Postgres costs less than the extra vector work it avoids.

### What got worse

**Hybrid slightly damages MRR** (0.800 vs 0.817). Consistent with Q1 in the section
above: RRF dilutes a strong vector hit by averaging in a lexical list that ranks generic
front matter highly.

**Reranking loses to hybrid on both RAGAS context metrics** — precision 0.936 vs 0.968,
recall 0.935 vs 0.980. This is not noise, and it points at a genuine disagreement between
the two families of measurement. Recall@5 and MRR ask *did you retrieve the chunks a
human marked as relevant*. RAGAS context precision and recall ask a model *are these five
passages the ones this reference answer needed*. The reranker optimises for the first and
occasionally trades away breadth: on Q6 it scored context precision 0.64 against hybrid's
1.00, having promoted the passages that most directly answer the question and dropped
adjacent table rows that the reference answer also drew on.

**Answer relevancy is flat — 0.823 / 0.814 / 0.821.** No pipeline is meaningfully better.
The metric scores only question against answer, ignoring context entirely, and the
generator produced near-identical answers from all three context sets. Retrieval quality
did not change what the model chose to say, only how well grounded it was. This is the
clearest evidence in the whole comparison that **a better retriever is not automatically
a better product** on questions the generator can already handle.

### The three open cases

**1. Does Cohere push the Q2 glossary chunk out of the top 3? No — it made it worse.**

| Pipeline | Rank of the glossary chunk (lines 1085-1096) |
| -------- | -------------------------------------------- |
| Hybrid | 3 |
| + GPT-4o-mini rerank | 3 (score 6/10) |
| + Cohere rerank | **2** (relevance 0.934 against 0.939 for the correct chunk) |

Cohere rates the glossary passage almost exactly as relevant as the Appendix B Tiers
table. And it is not obviously wrong to: that chunk *does* define "CSF Tier" and names all
four Tiers. It is a real answer to half the question and a poor source for the other half,
and a cross-encoder trained on relevance has no notion of "this is a glossary, prefer the
substantive section." The instruction that `gpt-4o-mini` could at least partly act on —
penalise glossary entries — has no equivalent in a reranking API. **This is the cost of
losing the ability to give the reranker instructions.**

Cohere did pull in the Tier table's own rows (lines 999-1023) at rank 4, which the LLM
reranker missed, so Q2's Recall@5 is 1.00 for both.

**2. Does it keep the Q1 GOVERN chunk? Yes, but lower.**

| Pipeline | Rank of Appendix A GOVERN (lines 623-637) |
| -------- | ----------------------------------------- |
| Naive | 4 |
| Hybrid | **not retrieved** |
| + GPT-4o-mini rerank | 3 |
| + Cohere rerank | 5 |

Both rerankers repair the hybrid's regression. Cohere recovers it at the last slot rather
than mid-context, and its overall Q1 Recall@5 is *better* than the LLM's (0.43 vs 0.29):
it kept more of the GOVERN material, just ranked lower.

**3. Recall@5, MRR and RAGAS diverge further — and they now point in opposite directions.**

This is the most interesting result in the whole comparison.

| | Recall@5 | MRR | Context precision | Context recall |
| - | -------- | --- | ----------------- | -------------- |
| GPT-4o-mini rerank | **0.704** | **1.000** | 0.936 | 0.935 |
| Cohere rerank | 0.615 | 0.950 | **0.989** | **1.000** |

The LLM reranker wins both hand-scored retrieval metrics. Cohere wins both LLM-judged
context metrics, and wins them nearly perfectly — context recall of **1.000** means the
judge found every reference answer fully supported by the five passages Cohere returned.

They cannot both be right about which retrieval is better, so it is worth being precise
about what each measures. Recall@5 counts chunks a human marked relevant. Context recall
asks a model whether the *reference answer* is attributable to the retrieved text. A
pipeline can retrieve fewer of the marked chunks while still covering everything the
answer needed — if the chunks it does return are the information-dense ones. That is what
Cohere is doing.

The per-question data shows it directly. On Q6 — Tier 3 versus Tier 4, whose answer is
spread across five consecutive table chunks — the LLM reranker scores Recall@5 1.00 and
Cohere 0.40. Cohere returned two of the five table chunks and filled the rest elsewhere,
yet still scored context recall 1.00, because those two chunks carried the substance.
Conversely on Q5 Cohere scores 0.83 against the LLM's 0.67.

MRR tells the smaller story: Cohere's 0.950 is a single question, Q8, where the first
relevant chunk landed at rank 2 instead of 1.

**The honest reading is that neither reranker is uniformly better.** The LLM reranker is
better at finding the specific chunks a human would point at. Cohere is better at
assembling a context that fully supports the answer. Which matters depends on whether you
are building citations or building answers.

### Cost of the evaluation

| | Three pipelines | + Cohere | Total |
| - | --------------- | -------- | ----- |
| Judge prompt tokens | 448 809 | 151 090 | 599 899 |
| Judge completion tokens | 47 665 | 15 666 | 63 331 |
| Judge embedding tokens | 2 071 | 707 | 2 778 |
| Judge API calls | 390 | 130 | 520 |
| Judge cost | US$0.0960 | US$0.0321 | **US$0.1281** |
| Pipeline runs | US$0.0145 (30) | US$0.0408 (18) | US$0.0553 |
| | | | **US$0.1834** |

The Cohere pipeline runs cost more than the other three combined for two reasons: the
notional US$0.002 rerank charge per query, and a discarded partial run — the first attempt
completed 8 of 10 questions before the rate limit stopped it, and those 8 were paid for.

**Cohere usage:** 10 search units for the evaluation, 1 per query, plus 3 during
development. Billed at zero on the trial key. Cohere reports `billed_units.search_units`
per call and no token counts — rerank pricing is per search unit, not per token.

Budget consumed to date: roughly **US$0.19 of US$5**.

### Limitations that remain open

- **Faithfulness could not be scored on 4 of 30 pairs.** The judge hit
  `IncompleteOutputException` — its structured output was truncated — on Q8 for all three
  pipelines and additionally on Q10 for the reranker. Q8 is the longest reference answer
  in the set, which is the likely cause. Means over different question sets are not
  comparable, so the table reports faithfulness over the **8 questions scored in all
  three pipelines**; the ordering is the same either way.
- **The judge is `gpt-4o-mini`, the same model that writes the answers.** A model grading
  its own output is lenient. Faithfulness here is a floor on obvious ungroundedness, not
  an independent verdict. A stronger judge would be the single biggest improvement to
  this harness.
- **Ten questions is a small set**, and the relevance judgements are the author's. Gaps
  of a few points mean nothing; the Recall@5 and MRR gaps are large enough to trust, the
  answer-relevancy differences are not.
- **Recall@5 is uncapped recall over the whole relevant set.** Q9 has 8 relevant chunks
  and 5 slots, so its ceiling is 0.625. The number compares pipelines, never questions.
- **Neither reranker solves the Q2 glossary chunk.** `gpt-4o-mini` leaves it at rank 3
  despite an explicit instruction to penalise glossary entries; Cohere promotes it to
  rank 2. The chunk is genuinely partly relevant, so this may be a flaw in the question
  rather than in the retrievers — a more decisive test case would be a passage that is
  lexically close and factually useless.
- **Cohere ran under a trial key**, rate limited to 10 calls/minute and throttled to one
  question every 8 seconds. Its latency is unaffected, but a production key might behave
  differently under load.
- **The two rerankers were scored on one corpus of 92 chunks from a single document.**
  The Cohere-versus-LLM result should not be generalised past that.

### When to use which

**Naive** is the right default when questions are paraphrase-heavy and the corpus is
clean — it is the cheapest, and its answers here were rarely wrong, only less grounded.

**Hybrid** is close to free: +8 % latency budget, +7 % cost, and it is the best pipeline
on both RAGAS context metrics. On this corpus it is the best value per dollar, and the
sensible production default.

**LLM reranking** costs **3.7× more and roughly 2× the latency** for a decisive retrieval
win and the best faithfulness. Worth it when a wrong or ungrounded answer is expensive —
compliance, support, anything auditable — and hard to justify for casual search, where it
buys a first-rank guarantee that the generator was largely papering over anyway. Its real
advantage over Cohere is that **you can instruct it**: the prompt penalising headings and
glossary entries is a lever a rerank API does not expose.

**Cohere reranking** is **9× the cost of hybrid** at list price and the most expensive
option here, but it is *faster* than the LLM reranker (5 286 ms against 6 496 ms) despite
the network hop, because a cross-encoder pass is cheaper than generating a scored list.
It produces the most complete contexts of any pipeline — context recall 1.000 — and was
the only one the judge could score on all ten questions. Choose it when the answer must be
fully supported and latency matters; choose the LLM reranker when you need control over
what "relevant" means, or when the cost difference matters more than 40 ms.

On this corpus, **hybrid alone remains the best value**, and the honest summary is that
both rerankers buy grounding, not correctness: answer relevancy never moved
(0.823 / 0.814 / 0.821 / 0.825) across a 4× spread in retrieval quality and a 9× spread
in cost.

