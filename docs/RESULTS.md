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

