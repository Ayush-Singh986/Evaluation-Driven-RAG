"""Render benchmark charts as dependency-free SVG.

    python -m evaluation.exports.charts <run_id>

Reads the run's summary.json and per-question retrieval scores and writes four SVGs
under docs/assets/ — SVG renders natively on GitHub and adds zero dependencies to the
harness. There is deliberately no plotting library here: the charts are the
documentation's static artifacts, regenerable from any completed run.

Charts:
  recall_mrr.svg          grouped bars, Recall@5 and MRR per pipeline
  quality_vs_cost.svg     scatter, cost/query (log) vs Recall@5
  latency_vs_quality.svg  scatter, latency vs Recall@5
  by_category.svg         grouped bars, Recall@5 by question category
"""

import argparse
import json
import math
import pathlib
import sys
import xml.dom.minidom

ROOT = pathlib.Path(__file__).resolve().parents[2]
REPORTS = ROOT / "evaluation" / "reports"
ASSETS = ROOT / "docs" / "assets"

ORDER = ["naive", "hybrid", "rerank_llm", "rerank_cohere"]
COLORS = {
    "naive": "#9AA5B1",
    "hybrid": "#4C72B0",
    "rerank_llm": "#DD8452",
    "rerank_cohere": "#55A868",
}
LABELS = {
    "naive": "Naive",
    "hybrid": "Hybrid",
    "rerank_llm": "+ GPT-4o-mini",
    "rerank_cohere": "+ Cohere",
}
CATEGORIES = [
    "adversarial_retrieval", "ambiguous", "factual_single_chunk",
    "multi_chunk", "multi_hop", "table_lookup",
]

W, H = 840, 460
ML, MR, MT, MB = 70, 28, 66, 84


def esc(value) -> str:
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def doc(title: str, subtitle: str, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" font-family="Segoe UI, Arial, sans-serif">\n'
        f"<rect width=\"{W}\" height=\"{H}\" fill=\"#ffffff\"/>\n"
        f'<text x="{ML}" y="32" font-size="18" font-weight="600" fill="#1a1a1a">{esc(title)}</text>\n'
        f'<text x="{ML}" y="52" font-size="12.5" fill="#555555">{esc(subtitle)}</text>\n'
        f"{body}\n</svg>\n"
    )


def frame(y_min: float, y_max: float, y_ticks: list[float], y_label: str,
          x_label: str, y_fmt=None) -> tuple[str, tuple[float, float, float, float, float]]:
    y_fmt = y_fmt or (lambda v: f"{v:.2f}")
    pw, ph = W - ML - MR, H - MT - MB
    x0, y0, x1, y1 = ML, MT, ML + pw, MT + ph
    out = [
        f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" stroke="#999999" stroke-width="1"/>',
        f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y1}" stroke="#999999" stroke-width="1"/>',
    ]
    for v in y_ticks:
        y = y1 - (v - y_min) / (y_max - y_min) * ph
        out.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}" stroke="#e5e5e5" stroke-width="1"/>')
        out.append(f'<text x="{x0 - 8}" y="{y + 4}" font-size="11" fill="#555555" text-anchor="end">{y_fmt(v)}</text>')
    out.append(f'<text x="{(x0 + x1) / 2:.1f}" y="{H - 26}" font-size="12.5" fill="#333333" text-anchor="middle">{esc(x_label)}</text>')
    cy = (y0 + y1) / 2
    out.append(f'<text x="20" y="{cy:.1f}" font-size="12.5" fill="#333333" text-anchor="middle" transform="rotate(-90 20 {cy:.1f})">{esc(y_label)}</text>')
    return "".join(out), (x0, y0, x1, y1, ph)


def legend(entries: list[tuple[str, str]]) -> str:
    total = sum(len(esc(label)) for _, label in entries) + 46 * len(entries)
    x = (W - total) / 2
    out = []
    for color, label in entries:
        out.append(f'<rect x="{x:.1f}" y="{H - 52}" width="14" height="14" rx="2" fill="{color}"/>')
        out.append(f'<text x="{x + 20:.1f}" y="{H - 40}" font-size="12" fill="#333333">{esc(label)}</text>')
        x += 46 + len(label) * 6.4
    return "".join(out)


def bar_chart(title: str, subtitle: str, groups: list[tuple[str, dict]],
              series: list[tuple[str, str, str]], y_label: str = "Score",
              y_ticks: tuple[float, float, list[float]] = (0.0, 1.0, [0.0, 0.25, 0.5, 0.75, 1.0]),
              note: str = "") -> str:
    y_min, y_max, ticks = y_ticks
    body, (x0, y0, x1, y1, ph) = frame(y_min, y_max, ticks, y_label, "Pipeline" if not note else note)
    pw = x1 - x0
    gw = pw / len(groups)
    bw = gw / (len(series) + 0.6)
    bars = []
    for gi, (label, values) in enumerate(groups):
        gx = x0 + gi * gw
        for si, (key, _, color) in enumerate(series):
            v = values.get(key)
            if v is None:
                continue
            h = (v - y_min) / (y_max - y_min) * ph
            bx = gx + bw * 0.8 + si * bw
            bars.append(f'<rect x="{bx:.1f}" y="{y1 - h:.1f}" width="{bw * 0.82:.1f}" height="{h:.1f}" fill="{color}" rx="1.5"/>')
            bars.append(f'<text x="{bx + bw * 0.41:.1f}" y="{y1 - h - 5:.1f}" font-size="10.5" fill="#333333" text-anchor="middle">{v:.3f}</text>')
        bars.append(f'<text x="{gx + gw / 2:.1f}" y="{y1 + 18}" font-size="11.5" fill="#333333" text-anchor="middle">{esc(label)}</text>')
    return doc(title, subtitle, body + "".join(bars) + legend([(c, l) for _, l, c in series]))


def scatter_chart(title: str, subtitle: str, points: list[tuple[float, float, str, str]],
                  x_label: str, y_label: str, x_min: float, x_max: float,
                  x_ticks: list[float], y_min: float, y_max: float, y_ticks: list[float],
                  x_fmt=None, note: str = "") -> str:
    x_fmt = x_fmt or (lambda v: f"{v:g}")
    y_fmt = lambda v: f"{v:.2f}"
    body, (x0, y0, x1, y1, ph) = frame(y_min, y_max, y_ticks, y_label, x_label, y_fmt)
    pw = x1 - x0
    out = []
    for v in x_ticks:
        x = x0 + (v - x_min) / (x_max - x_min) * pw
        out.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y1}" stroke="#e5e5e5" stroke-width="1"/>')
        out.append(f'<text x="{x:.1f}" y="{y1 + 18}" font-size="11" fill="#555555" text-anchor="middle">{x_fmt(v)}</text>')
    for px, py, name, color in points:
        x = x0 + (px - x_min) / (x_max - x_min) * pw
        y = y1 - (py - y_min) / (y_max - y_min) * ph
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{color}" stroke="#ffffff" stroke-width="1.5"/>')
        out.append(f'<text x="{x:.1f}" y="{y - 11:.1f}" font-size="11.5" fill="#333333" text-anchor="middle" font-weight="600">{esc(name)}</text>')
    return doc(title, subtitle, body + "".join(out))


def main() -> None:
    ap = argparse.ArgumentParser(description="Render benchmark charts as SVG.")
    ap.add_argument("run_id")
    args = ap.parse_args()

    run_dir = REPORTS / args.run_id
    if not (run_dir / "summary.json").exists():
        sys.exit(f"no summary.json at {run_dir} — run evaluation.exports.report first")
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    retrieval = json.loads((run_dir / "metrics_retrieval.json").read_text(encoding="utf-8"))
    dataset = json.loads(
        (ROOT / "evaluation" / "datasets" / f"{summary['dataset']}.json").read_text(encoding="utf-8")
    )
    meta = {q["id"]: q for q in dataset["questions"]}

    rows = summary["rows"]
    pipelines = [p for p in ORDER if p in rows]

    # 1. Recall@5 / MRR per pipeline.
    groups = [(LABELS[p], {"recall_at_5": rows[p]["recall_at_5"], "mrr": rows[p]["mrr"]}) for p in pipelines]
    svg1 = bar_chart(
        "Recall@5 y MRR por pipeline",
        "Benchmark de 100 preguntas — cuanto más alto, mejor",
        groups,
        [("recall_at_5", "Recall@5", "#1f6feb"), ("mrr", "MRR", "#8957e5")],
    )

    # 2. Quality vs cost (log scale).
    pts2 = [(rows[p]["cost_usd"], rows[p]["recall_at_5"], LABELS[p], COLORS[p]) for p in pipelines]
    svg2 = scatter_chart(
        "Calidad vs coste por pipeline",
        "Recall@5 frente a coste por consulta (escala logarítmica)",
        pts2, "Coste por consulta (USD)", "Recall@5",
        x_min=1e-4, x_max=5e-3, x_ticks=[2e-4, 5e-4, 1e-3, 2e-3, 5e-3],
        y_min=0.5, y_max=0.9, y_ticks=[0.5, 0.6, 0.7, 0.8, 0.9],
        x_fmt=lambda v: f"${v:g}",
    )

    # 3. Latency vs quality.
    pts3 = [(rows[p]["latency_ms"], rows[p]["recall_at_5"], LABELS[p], COLORS[p]) for p in pipelines]
    svg3 = scatter_chart(
        "Latencia vs calidad por pipeline",
        "Recall@5 frente a latencia media de la consulta",
        pts3, "Latencia media (ms)", "Recall@5",
        x_min=2000, x_max=5600, x_ticks=[2000, 3000, 4000, 5000],
        y_min=0.5, y_max=0.9, y_ticks=[0.5, 0.6, 0.7, 0.8, 0.9],
    )

    # 4. Recall@5 by category. The `negative` category has no defined Recall@5
    # (empty relevant set by design) and is documented instead of plotted.
    groups4 = []
    for cat in CATEGORIES:
        ids = [qid for qid in meta if meta[qid]["category"] == cat]
        values = {}
        for p in pipelines:
            per = retrieval[p]["per_question"]
            vals = [per[q]["recall_at_5"] for q in ids if per[q]["recall_at_5"] is not None]
            values[p] = sum(vals) / len(vals) if vals else None
        groups4.append((cat, values))
    svg4 = bar_chart(
        "Recall@5 por categoría de pregunta",
        "La categoría `negative` (10 preguntas) no tiene Recall@5 definido y se omite",
        groups4,
        [(p, LABELS[p], COLORS[p]) for p in pipelines],
        y_ticks=(0.0, 1.0, [0.0, 0.25, 0.5, 0.75, 1.0]),
    )

    ASSETS.mkdir(parents=True, exist_ok=True)
    for name, svg in (
        ("recall_mrr.svg", svg1),
        ("quality_vs_cost.svg", svg2),
        ("latency_vs_quality.svg", svg3),
        ("by_category.svg", svg4),
    ):
        path = ASSETS / name
        xml.dom.minidom.parseString(svg)  # well-formedness check before writing
        path.write_text(svg, encoding="utf-8")
        print(f"wrote {path}")
    print(f"\ncharts for {args.run_id} -> {ASSETS}")


if __name__ == "__main__":
    main()
