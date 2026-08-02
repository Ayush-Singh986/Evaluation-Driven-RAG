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

## Running a benchmark

```powershell
python -m evaluation.runners.pipelines --dataset benchmark_v1
python -m evaluation.runners.pipelines --dataset benchmark_v1 --pipelines naive,hybrid
python -m evaluation.runners.pipelines --dataset benchmark_v1 --difficulty hard
python -m evaluation.runners.pipelines --dataset benchmark_v1 --questions Q4,Q7
python -m evaluation.runners.pipelines --resume 20260802T133911__benchmark_v1__0fe0aed
```

Each run creates `reports/<run_id>/` holding `runs.json` and a `manifest.json` recording
the dataset, its SHA-256, the label set, the corpus fingerprint and the git commit.
`runs.json` is written after **every question**, so a run that dies halfway keeps
everything already paid for, and `--resume` calls only the pairs that are missing or
failed. Transient failures are retried up to three times with a backoff longer than the
throttle, because the usual cause is a rate-limit window that has to drain.

## Scoring and reports

```powershell
python -m evaluation.metrics.retrieval <run_id>       # Recall@5, MRR — free
.\evaluation\score.ps1 <run_id> --concurrency 8       # RAGAS — costs judge tokens
python -m evaluation.exports.report <run_id>          # summary.json + .csv + .md
python -m evaluation.exports.report --latest
```

### Judge throughput and what a 100-question run costs

The frozen scorer awaited one metric at a time. The scorer here runs the four metrics of
a pair concurrently *and* many pairs at once, bounded by `--concurrency`.

Measured at concurrency 8: **65 judge calls in 21 s — 3.1 calls/s**, ~13 calls and
US$0.0030 per (question, pipeline) pair. The old sequential scorer was never precisely
timed, so this is reported as throughput rather than as a speed-up multiple.

Projecting a full 100-question, 4-pipeline run — 400 pairs, ~5 200 judge calls:

| | Estimate |
| - | -------- |
| Wall time at concurrency 8 | **~28 min** |
| Judge cost | **~US$1.20** |
| Pipeline cost | ~US$0.37 |

Against a remaining budget of ~US$4.81 that is **roughly three full runs**. Raise
`--concurrency` until OpenAI rate limits bite; the Cohere throttle is separate and lives
in the runner, not here.

Judge usage now **accumulates** across scoring sessions rather than being overwritten, so
a run scored in two passes reports its true total.

`summary.md` is written to be pasted into `docs/RESULTS.md`, so published tables come
from a command instead of from someone retyping numbers — the gap that made the original
results unreproducible by anything in the repository.

Every RAGAS mean is taken over the questions scored successfully in **every** pipeline,
and the sample size ships with the table. The judge occasionally fails on one pipeline
and not another, and averaging each over whatever it happened to score compares different
question sets while calling the difference a result.

## Tests

```powershell
python -m evaluation.validate_migration      # labels reproduce the published Recall@5/MRR
python -m evaluation.test_published_parity   # all 33 published values, end to end
```

`test_published_parity.py` pins the four-pipeline table from `docs/RESULTS.md` and drives
the real dataset, labels, registry, metrics and aggregator to reproduce it. Comparison
is at the precision actually published — three decimals, not float equality, because a
tighter assertion would claim something the document never did.

## Reproducibility: what is and is not deterministic

Re-running one question through the naive pipeline returned the **identical five chunks**
in the identical order, and a **different answer string**.

- **Retrieval is deterministic.** Same query, same corpus, same ranking. Recall@5 and MRR
  are exactly reproducible, which is why `validate_migration.py` asserts equality rather
  than a tolerance.
- **Generation is not.** `gpt-4o-mini` at temperature 0 is not bit-reproducible, so
  faithfulness, answer relevancy and both context metrics carry run-to-run variance on
  top of judge variance.

The practical consequence: **do not compare RAGAS numbers across runs and call a small
difference a change.** Compare pipelines within one run, where they saw the same corpus
and the same judge in the same session. Run-to-run drift has not been quantified here,
and until it is, treat differences under a few points as unmeasured.

## Ground truth honesty

Reference answers restate only text present in the indexed corpus — built by reading the
92 chunks, not the PDF and not from outside knowledge. Relevance labels are the author's
judgement. This is a hand-built set for a portfolio project, not an authoritative
benchmark.
