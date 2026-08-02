"""Resolve the relevance labels file for a dataset, and refuse to score against a mismatch.

Each dataset carries its own relevance labels: `benchmark_v1` -> `relevance_labels.json`,
`benchmark_extended_v2` -> `relevance_labels_v2.json`. A hardcoded path is how a v2 run
was about to be scored against v1 labels — the manifest would have recorded the wrong
file and the scorer would have crashed on the first Q11. Selection is explicit per
dataset, and checked against the dataset declared inside the label file itself, so a
mismatch fails loudly instead of scoring silently against the wrong ground truth.
"""

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
GROUND_TRUTH = ROOT / "ground_truth"

LABEL_FILES = {
    "benchmark_v1": "relevance_labels.json",
    "benchmark_extended_v2": "relevance_labels_v2.json",
}


def labels_path_for(dataset: str) -> pathlib.Path:
    name = LABEL_FILES.get(dataset)
    if name is None:
        sys.exit(f"{dataset}: no relevance labels mapped — add it to LABEL_FILES first")
    path = GROUND_TRUTH / name
    if not path.exists():
        sys.exit(f"{dataset}: labels file missing at {path}")
    return path


def labels_for(dataset: str) -> tuple[pathlib.Path, dict]:
    """(path, labels) for a dataset, failing if the file declares another dataset."""
    path = labels_path_for(dataset)
    data = json.loads(path.read_text(encoding="utf-8"))
    declared = data.get("dataset")
    if declared != dataset:
        sys.exit(
            f"{path.name} declares dataset '{declared}' but the run is over '{dataset}' — "
            "refusing to score against the wrong labels"
        )
    return path, data["labels"]
