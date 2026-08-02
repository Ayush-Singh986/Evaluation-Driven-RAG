"""Verify that every relative link and image in the public docs resolves.

POSIX-friendly port of the link check from docs/PREPUBLISH_CHECKLIST.md so the same
verification runs in CI. Exits 1 on the first broken reference.

    python .github/check_links.py
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FILES = [
    "README.md",
    "docs/RAG_BENCHMARK_REPORT.md",
    "docs/RESULTS.md",
    "docs/HANDOFF.md",
    "docs/PREPUBLISH_CHECKLIST.md",
    "evaluation/README.md",
    "eval/README.md",
]


def main() -> int:
    broken = 0
    for name in FILES:
        path = ROOT / name
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"\]\(([^)]+)\)", text):
            target = m.group(1)
            if target.startswith(("http", "#")):
                continue
            resolved = (path.parent / target.split("#")[0]).resolve()
            if not resolved.exists():
                print(f"BROKEN {name}: {target}")
                broken += 1
        for m in re.finditer(r'<img src="([^"]+)"', text):
            target = m.group(1)
            if target.startswith("http"):
                continue
            resolved = (path.parent / target).resolve()
            if not resolved.exists():
                print(f"BROKEN IMG {name}: {target}")
                broken += 1
    if broken:
        print(f"{broken} broken reference(s)")
        return 1
    print("all links resolve")
    return 0


if __name__ == "__main__":
    sys.exit(main())
