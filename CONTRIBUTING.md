# Contributing

This is a research / portfolio repository built around one idea: **everything is
measurable**. Every number in the docs is the output of a versioned run, not a
transcription.

## Ground rules

- **Never commit credentials.** Keys live in `.env` (gitignored) and in n8n
  credentials. If a key appears in a commit, treat it as compromised and rotate it
  (see `SECURITY.md`).
- **Never modify the frozen harness** (`eval/`). It produced the v1 numbers and is
  kept byte-for-byte unchanged so they stay reproducible. New work belongs in
  `evaluation/`.
- **Never hand-edit benchmark results.** Scores come from `evaluation.runners.*`,
  `evaluation.metrics.*` and `evaluation.exports.*`; changing a number means
  re-running the pipeline, not editing a file.
- **Never modify the RAG pipelines in isolation.** Retrieval is the controlled
  variable of the benchmark: any change to `workflows/` or a prompt must be followed
  by a new run that includes its `run_id`.

## Process

- Conventional Commits: `feat:`, `fix:`, `docs:`, `chore:`.
- One logical change per commit.
- A benchmark-affecting change ships with its run_id and the regenerated metrics.
- Run the checks locally before pushing:

```bash
python .github/check_links.py
python -m evaluation.metrics.retrieval 20260802T142452__benchmark_extended_v2__e21536f
```
