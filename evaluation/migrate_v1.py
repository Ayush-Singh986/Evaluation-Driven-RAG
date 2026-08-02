"""One-shot migration of the frozen eval/ question set into the new layout.

Kept in the repository rather than deleted: it is the provenance record for
benchmark_v1. Anyone doubting that the new dataset is faithful to the old one can run
this and diff the output.

    python -m evaluation.migrate_v1

It splits eval/ground_truth.json into three files that used to be one:

  datasets/benchmark_v1.json         what is asked  (question, category, difficulty)
  ground_truth/relevance_labels.json which chunks answer it  (a judgement, revisable)
  ground_truth/chunk_registry.json   what a chunk id means  (generated separately)

The split matters because the three change for different reasons. A relevance
judgement can be revised without touching the question text, and one dataset can carry
more than one label set — from different annotators, or at different strictness.
"""

import json
import pathlib
import sys

from evaluation.runners import registry

ROOT = pathlib.Path(__file__).resolve().parents[1]
LEGACY = ROOT / "eval" / "ground_truth.json"
DATASET = ROOT / "evaluation" / "datasets" / "benchmark_v1.json"
LABELS = ROOT / "evaluation" / "ground_truth" / "relevance_labels.json"

# Difficulty, assigned by the documented criteria in evaluation/README.md:
#   easy   — answer sits mainly in one chunk or section
#   medium — requires combining several chunks or related context
#   hard   — multi-hop reasoning, tables, relations between concepts, or precise
#            retrieval from a place the wording does not point at
#
# Every judgement below names why. Note that no question in v1 is easy: the set was
# written to stress retrieval, which means the easy band is entirely untested and any
# claim about it is unsupported by this benchmark.
DIFFICULTY = {
    "Q1": ("medium", "Six Functions are listed across four consecutive Core chunks; the GOVERN half needs one more."),
    "Q2": ("hard", "Tier names come from Sec. 3.2, the Tier 1 governance cells from a table in Appendix B."),
    "Q3": ("medium", "Both Profile types are defined in Sec. 3.1, but across two adjacent chunks."),
    "Q4": ("medium", "Hierarchy is stated in Sec. 2; the Category/Subcategory relation is in a later chunk."),
    "Q5": ("medium", "Definition in Sec. 4, the 'where maintained' half only in the Appendix A preamble."),
    "Q6": ("hard", "A two-column table comparison spanning five consecutive chunks of Appendix B."),
    "Q7": ("hard", "Function description in Sec. 2, Category identifiers in Table 1, both split across chunks."),
    "Q8": ("medium", "Five numbered steps run across four chunks of one section, in order."),
    "Q9": ("hard", "Multi-hop: the Preface, GOVERN in Sec. 2, Sec. 5.2, and the GV.SC Subcategories in Appendix A."),
    "Q10": ("medium", "Audience is in the front matter; the 'alongside other frameworks' half is in Sec. 1 and 5.2."),
}


def main() -> None:
    if not LEGACY.exists():
        sys.exit(f"missing {LEGACY}")
    legacy = json.loads(LEGACY.read_text(encoding="utf-8"))
    reg = registry.load()

    questions, labels = [], {}
    for q in legacy["questions"]:
        qid = q["id"]
        difficulty, why = DIFFICULTY[qid]
        questions.append(
            {
                "id": qid,
                "category": q["type"],
                "difficulty": difficulty,
                "question": q["question"],
                "reference_answer": q["reference"],
                "evaluation_notes": why,
                "source_sections": q["source_sections"],
            }
        )

        # Translate the legacy line-number labels into chunk ids. Going through the
        # registry rather than trusting the legacy relevant_chunk_ids means a mismatch
        # between the two legacy fields would surface here instead of silently
        # producing labels that point at the wrong text.
        chunks = []
        for line in q["relevant_lines"]:
            cid = reg["by_line_from"].get(line)
            if cid is None:
                sys.exit(f"{qid}: no chunk starts at line {line}; registry is stale")
            chunks.append(cid)

        from_rows = [reg["by_row_id"].get(r) for r in q["relevant_chunk_ids"]]
        if from_rows != chunks:
            sys.exit(
                f"{qid}: legacy relevant_lines and relevant_chunk_ids disagree\n"
                f"  by line: {chunks}\n  by row:  {from_rows}"
            )

        labels[qid] = {"relevant_chunks": chunks}

    DATASET.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "name": "benchmark_v1",
                "description": (
                    "The ten questions the four-pipeline comparison was built on. "
                    "Frozen: results in docs/RESULTS.md refer to this exact set."
                ),
                "corpus": legacy["corpus"],
                "question_count": len(questions),
                "questions": questions,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    LABELS.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "dataset": "benchmark_v1",
                "chunk_registry_sha256": reg["content_sha256"],
                "provenance": legacy["provenance"],
                "labels": labels,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print(f"{len(questions)} questions -> {DATASET.name}, {LABELS.name}")
    for level in ("easy", "medium", "hard"):
        n = sum(1 for q in questions if q["difficulty"] == level)
        print(f"  {level:<7} {n}")


if __name__ == "__main__":
    main()
