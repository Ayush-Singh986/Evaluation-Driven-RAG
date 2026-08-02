# Evaluation framework

Benchmark harness built to scale from the ten questions the published comparison used to
a hundred, without the results moving underneath.

Supersedes `eval/`, which is **frozen**: it produced every number in `docs/RESULTS.md`
and stays exactly as it was so those results remain reproducible by the code that made
them. New work happens here.

## Layout

```
evaluation/
├── datasets/
│   ├── benchmark_v1.json           the 10 published questions, frozen
│   └── benchmark_extended_v2.json  skeleton for 100, not yet authored
├── ground_truth/
│   ├── relevance_labels.json       which chunks answer which question
│   └── chunk_registry.json         chunk_001 ↔ row id ↔ line range (generated)
├── runners/                        pipeline execution
├── metrics/                        scoring
├── reports/<run_id>/               one directory per run, never overwritten
└── exports/                        JSON / CSV / Markdown
```

### Why datasets and labels are separate files

They change for different reasons. A relevance judgement can be revised — by a second
annotator, or at a different strictness — without touching a single question. One dataset
can carry several label sets. Keeping them in one file, as `eval/ground_truth.json` did,
makes every re-judgement look like a change to the benchmark itself.

### The chunk registry

The benchmark says `chunk_001`. Supabase says row `375`. The pipelines say neither — the
naive pipeline's vector-store node never exposes a row id, so the only identifier all four
emit is the chunk's starting line number.

`chunk_registry.json` is the join between the three, generated from the store itself:

```powershell
python -m evaluation.runners.registry
```

`chunk_id` is assigned by ascending row id. **Regenerate only after a re-ingestion** — new
chunk boundaries invalidate every label that refers to a `chunk_id`. The file carries a
SHA-256 of the concatenated chunk text, and `relevance_labels.json` records the digest it
was written against, so a silent corpus change is detectable rather than merely likely to
be noticed.

## Difficulty criteria

Assigned per question and recorded with a one-line reason in `evaluation_notes`.

| Level | Criterion |
| ----- | --------- |
| `easy` | The answer sits mainly in **one** chunk or section. |
| `medium` | Requires **combining several chunks** or surrounding context. |
| `hard` | Requires **multi-hop reasoning, tables, relations between concepts, or precise retrieval** from somewhere the question's wording does not point at. |

Judge by what the *answer* demands, not by how the question reads. A short question whose
answer is scattered across an appendix table is `hard`.

**benchmark_v1 is 0 easy / 6 medium / 4 hard.** The set was written to stress retrieval,
so the easy band is entirely untested and no published result says anything about
single-chunk lookups. Closing that is the main reason v2 exists.

## Provenance

`benchmark_v1` was migrated from `eval/ground_truth.json` by `migrate_v1.py`, kept in the
repository as the provenance record. `validate_migration.py` recomputes Recall@5 and MRR
from the new dataset against the frozen runs and asserts **exact** equality with the
published values:

```powershell
python -m evaluation.migrate_v1
python -m evaluation.validate_migration
```

Both must pass before anything in this directory is trusted.

## Ground truth honesty

Reference answers restate only text present in the indexed corpus — built by reading the
92 chunks, not the PDF and not from outside knowledge. Relevance labels are the author's
judgement. This is a hand-built set for a portfolio project, not an authoritative
benchmark.
