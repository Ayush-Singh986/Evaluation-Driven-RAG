"""Validate a benchmark dataset before it is ever run.

    python -m evaluation.validate_dataset benchmark_extended_v2

Checks, in the order a broken dataset usually breaks:

  1. schema        every question carries every required field, non-empty
  2. ids           unique, well-formed, and Q1-Q10 unchanged from benchmark_v1
  3. chunks        every relevant_chunks entry exists in the chunk registry
  4. ground truth  every question has a reference answer; non-negative questions
                   have at least one relevant chunk, negative ones have none
  5. duplicates    no identical or near-identical questions
  6. balance       category and difficulty distributions against the stated targets

Exits non-zero if any check fails, so it can gate a commit.
"""

import argparse
import json
import pathlib
import re
import sys
from difflib import SequenceMatcher

from evaluation.runners import registry

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATASETS = ROOT / "evaluation" / "datasets"
V1 = DATASETS / "benchmark_v1.json"

REQUIRED = ("id", "category", "difficulty", "question", "reference_answer",
            "relevant_chunks", "evaluation_notes")
CATEGORIES = {"factual_single_chunk", "multi_chunk", "multi_hop", "table_lookup",
              "ambiguous", "negative", "adversarial_retrieval"}
DIFFICULTIES = {"easy", "medium", "hard"}

TARGET_CATEGORIES = {
    "factual_single_chunk": 15, "multi_chunk": 20, "multi_hop": 15,
    "table_lookup": 15, "ambiguous": 10, "negative": 10, "adversarial_retrieval": 15,
}
# Tolerance on the per-category target. A question forced into a cell to hit a quota is
# worse than an uneven distribution, so this is a band, not an equality.
CATEGORY_TOLERANCE = 2
# Near-duplicate threshold on normalised question text. 0.85 catches rephrasings while
# leaving deliberately parallel questions — "what does Table 2 say about Tier N" — alone.
SIMILARITY_THRESHOLD = 0.85


def normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", nargs="?", default="benchmark_extended_v2")
    args = ap.parse_args()

    path = DATASETS / f"{args.dataset}.json"
    if not path.exists():
        sys.exit(f"no dataset at {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    questions = data["questions"]
    reg = registry.load()
    known_chunks = {c["chunk_id"] for c in reg["chunks"]}

    failures, warnings = [], []

    # 1. schema
    for q in questions:
        for field in REQUIRED:
            if field not in q:
                failures.append(f"{q.get('id', '?')}: missing field '{field}'")
            elif field != "relevant_chunks" and not str(q[field]).strip():
                failures.append(f"{q.get('id', '?')}: empty field '{field}'")
        if q.get("category") not in CATEGORIES:
            failures.append(f"{q.get('id')}: unknown category '{q.get('category')}'")
        if q.get("difficulty") not in DIFFICULTIES:
            failures.append(f"{q.get('id')}: unknown difficulty '{q.get('difficulty')}'")

    # 2. ids
    ids = [q["id"] for q in questions]
    for dup in {i for i in ids if ids.count(i) > 1}:
        failures.append(f"duplicate id: {dup}")
    for qid in ids:
        if not re.fullmatch(r"Q\d+", qid):
            failures.append(f"malformed id: {qid}")

    if V1.exists():
        v1 = {q["id"]: q for q in json.loads(V1.read_text(encoding="utf-8"))["questions"]}
        current = {q["id"]: q for q in questions}
        for qid, original in v1.items():
            if qid not in current:
                failures.append(f"{qid}: carried-over question missing from {args.dataset}")
                continue
            for field in ("question", "reference_answer"):
                if current[qid][field] != original[field]:
                    failures.append(f"{qid}: '{field}' differs from benchmark_v1")
            if current[qid]["difficulty"] != original["difficulty"]:
                failures.append(f"{qid}: difficulty differs from benchmark_v1")

    # 3. chunks exist
    for q in questions:
        for chunk in q.get("relevant_chunks", []):
            if chunk not in known_chunks:
                failures.append(f"{q['id']}: relevant chunk '{chunk}' is not in the registry")
        if len(set(q.get("relevant_chunks", []))) != len(q.get("relevant_chunks", [])):
            failures.append(f"{q['id']}: relevant_chunks contains a duplicate")

    # 4. ground truth completeness
    for q in questions:
        chunks = q.get("relevant_chunks", [])
        if q.get("category") == "negative":
            if chunks:
                failures.append(f"{q['id']}: negative question must have no relevant chunks")
            if "does not answer" not in q.get("reference_answer", "").lower():
                warnings.append(f"{q['id']}: negative reference answer does not state the corpus cannot answer it")
        elif not chunks:
            failures.append(f"{q['id']}: no relevant chunks")

    # 5. duplicates and near-duplicates
    normalised = [(q["id"], normalise(q["question"])) for q in questions]
    for i, (id_a, a) in enumerate(normalised):
        for id_b, b in normalised[i + 1:]:
            if a == b:
                failures.append(f"{id_a} and {id_b}: identical question text")
            elif SequenceMatcher(None, a, b).ratio() >= SIMILARITY_THRESHOLD:
                warnings.append(
                    f"{id_a} / {id_b}: near-identical "
                    f"({SequenceMatcher(None, a, b).ratio():.2f})"
                )

    # 6. balance
    by_cat, by_diff = {}, {}
    for q in questions:
        by_cat[q["category"]] = by_cat.get(q["category"], 0) + 1
        by_diff[q["difficulty"]] = by_diff.get(q["difficulty"], 0) + 1
    for category, target in TARGET_CATEGORIES.items():
        got = by_cat.get(category, 0)
        if abs(got - target) > CATEGORY_TOLERANCE:
            failures.append(f"category '{category}': {got} questions, target {target} (±{CATEGORY_TOLERANCE})")
    for level in DIFFICULTIES:
        if by_diff.get(level, 0) == 0:
            failures.append(f"difficulty '{level}': no questions")

    print(f"{args.dataset}: {len(questions)} questions")
    print("  category:  " + ", ".join(f"{k} {v}" for k, v in sorted(by_cat.items())))
    print("  difficulty: " + ", ".join(f"{k} {by_diff.get(k, 0)}" for k in ("easy", "medium", "hard")))
    labelled = sum(len(q.get("relevant_chunks", [])) for q in questions)
    print(f"  {labelled} chunk labels across {sum(1 for q in questions if q.get('relevant_chunks'))} answerable questions")
    print()

    for w in warnings:
        print(f"WARN {w}")
    if failures:
        for f in failures:
            print(f"FAIL {f}")
        print(f"\n{len(failures)} failure(s)")
        sys.exit(1)
    print(f"PASS — 6 checks, {len(warnings)} warning(s)")


if __name__ == "__main__":
    main()
