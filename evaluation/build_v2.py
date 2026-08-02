"""Assemble benchmark_extended_v2 from benchmark_v1 plus the authored questions.

Q1-Q10 are spliced in from benchmark_v1 and its label file rather than retyped, so
they are identical by construction. Their `category` is remapped into the v2 taxonomy —
benchmark_v1's own file is never touched, and `validate_dataset.py` asserts that id,
question and reference_answer are unchanged.

    python -m evaluation.build_v2
"""

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
V1 = ROOT / "evaluation" / "datasets" / "benchmark_v1.json"
V1_LABELS = ROOT / "evaluation" / "ground_truth" / "relevance_labels.json"
NEW = ROOT / "evaluation" / "datasets" / "_v2_new_questions.json"
OUT = ROOT / "evaluation" / "datasets" / "benchmark_extended_v2.json"
OUT_LABELS = ROOT / "evaluation" / "ground_truth" / "relevance_labels_v2.json"

# benchmark_v1 predates the v2 taxonomy. Its `type` values map on as follows; the
# questions themselves are unchanged.
CATEGORY_MAP = {
    "Q1": "multi_chunk",
    "Q2": "table_lookup",
    "Q3": "multi_chunk",
    "Q4": "multi_chunk",
    "Q5": "multi_hop",
    "Q6": "table_lookup",
    "Q7": "table_lookup",
    "Q8": "multi_chunk",
    "Q9": "multi_hop",
    "Q10": "multi_hop",
}

FIELDS = ("id", "category", "difficulty", "question", "reference_answer",
          "relevant_chunks", "evaluation_notes")


def main() -> None:
    v1 = json.loads(V1.read_text(encoding="utf-8"))
    v1_labels = json.loads(V1_LABELS.read_text(encoding="utf-8"))["labels"]
    new = json.loads(NEW.read_text(encoding="utf-8"))["questions"]

    questions = []
    for q in v1["questions"]:
        questions.append({
            "id": q["id"],
            "category": CATEGORY_MAP[q["id"]],
            "difficulty": q["difficulty"],
            "question": q["question"],
            "reference_answer": q["reference_answer"],
            "relevant_chunks": v1_labels[q["id"]]["relevant_chunks"],
            "evaluation_notes": q["evaluation_notes"],
        })
    for q in new:
        missing = [f for f in FIELDS if f not in q]
        if missing:
            sys.exit(f"{q.get('id')}: missing field(s) {missing}")
        questions.append({f: q[f] for f in FIELDS})

    by_category, by_difficulty = {}, {}
    for q in questions:
        by_category[q["category"]] = by_category.get(q["category"], 0) + 1
        by_difficulty[q["difficulty"]] = by_difficulty.get(q["difficulty"], 0) + 1

    OUT.write_text(json.dumps({
        "schema_version": 1,
        "name": "benchmark_extended_v2",
        "description": (
            "100 questions over the CSF 2.0 corpus, spanning realistic RAG usage rather "
            "than retrieval stress alone. Q1-Q10 are benchmark_v1 unchanged, recategorised "
            "into the v2 taxonomy. Q11 onward are new."
        ),
        "corpus": v1["corpus"],
        "question_count": len(questions),
        "category_counts": dict(sorted(by_category.items())),
        "difficulty_counts": {k: by_difficulty.get(k, 0) for k in ("easy", "medium", "hard")},
        "carried_over_from_v1": sorted(CATEGORY_MAP),
        "questions": questions,
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    # The metrics code reads labels from a label file, so mirror the in-dataset
    # relevant_chunks into one. The dataset is the source of truth for v2; this file is
    # generated and must never be hand-edited.
    OUT_LABELS.write_text(json.dumps({
        "schema_version": 1,
        "dataset": "benchmark_extended_v2",
        "generated_by": "evaluation/build_v2.py — do not hand-edit",
        "provenance": (
            "Reference answers restate only text present in the 92 indexed chunks. "
            "Relevance labels are the author's judgement, marked by reading the indexed "
            "text rather than the PDF. Negative questions carry an empty relevant_chunks "
            "list by design: the corpus cannot answer them."
        ),
        "labels": {q["id"]: {"relevant_chunks": q["relevant_chunks"]} for q in questions},
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"{len(questions)} questions -> {OUT.name}, {OUT_LABELS.name}")
    print("category:", dict(sorted(by_category.items())))
    print("difficulty:", {k: by_difficulty.get(k, 0) for k in ("easy", "medium", "hard")})


if __name__ == "__main__":
    main()
