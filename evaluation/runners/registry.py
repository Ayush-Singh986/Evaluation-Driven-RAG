"""Chunk registry: stable, human-readable ids for the indexed corpus.

The benchmark refers to chunks as `chunk_001`. Supabase knows them as bigserial row
ids, and the pipelines report neither — the naive pipeline's vector-store node never
exposes the row id, so the only identifier all four pipelines emit is the chunk's
starting line number from `metadata.loc.lines`.

This registry is the join between those three namings. It is generated from the store
itself (workflow `07 — Dump chunks`), never hand-written, so it cannot drift from what
is actually indexed.

    python -m evaluation.runners.registry

Regenerate it only after a re-ingestion. `chunk_001` is assigned by ascending row id,
so it is stable as long as the table is, and re-ingesting invalidates every label that
refers to it — which is why the file records the row count and a content fingerprint.
"""

import hashlib
import json
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "evaluation" / "ground_truth" / "chunk_registry.json"
DUMP_URL = "http://127.0.0.1:5681/webhook/dump-chunks"


def fetch_chunks() -> list[dict]:
    req = urllib.request.Request(
        DUMP_URL, data=b"{}", headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if isinstance(data, list):
        data = data[0]
    return data["chunks"]


def build(chunks: list[dict]) -> dict:
    ordered = sorted(chunks, key=lambda c: c["id"])
    entries = []
    for i, c in enumerate(ordered, start=1):
        entries.append(
            {
                "chunk_id": f"chunk_{i:03d}",
                "row_id": c["id"],
                "line_from": c["from"],
                "line_to": c["to"],
                "chars": len(c["content"]),
            }
        )
    # Fingerprint of the content itself, not of the ids. If the corpus is re-ingested
    # with different chunking, the row ids may look similar while the text has moved;
    # this is what catches that.
    digest = hashlib.sha256(
        "\n".join(c["content"] for c in ordered).encode("utf-8")
    ).hexdigest()
    return {
        "schema_version": 1,
        "corpus": "NIST.CSWP.29.pdf",
        "chunk_count": len(entries),
        "content_sha256": digest,
        "note": (
            "Generated from the vector store by evaluation/runners/registry.py. "
            "chunk_id is assigned by ascending row id. Regenerating after a "
            "re-ingestion invalidates every relevance label that refers to a chunk_id."
        ),
        "chunks": entries,
    }


def load() -> dict:
    """Registry plus the lookups the runners and metrics need."""
    if not OUT.exists():
        sys.exit(f"no chunk registry at {OUT}. Run: python -m evaluation.runners.registry")
    reg = json.loads(OUT.read_text(encoding="utf-8"))
    reg["by_line_from"] = {c["line_from"]: c["chunk_id"] for c in reg["chunks"]}
    reg["by_row_id"] = {c["row_id"]: c["chunk_id"] for c in reg["chunks"]}
    reg["line_from_of"] = {c["chunk_id"]: c["line_from"] for c in reg["chunks"]}
    return reg


def main() -> None:
    registry = build(fetch_chunks())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    print(f"{registry['chunk_count']} chunks -> {OUT}")
    print(f"content sha256: {registry['content_sha256'][:16]}...")


if __name__ == "__main__":
    main()
