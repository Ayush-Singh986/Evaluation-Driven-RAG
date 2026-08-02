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
