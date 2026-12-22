"""把一轮实验的记录算成几个数，并画一张 SVG 图。只用标准库。

用法：python3 report.py out/keda --expected 60
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path


def percentile(values: list[float], q: float) -> float:
    """最近秩法：q 取 0 到 100。"""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


def replica_seconds(timeline: list[dict[str, float]]) -> float:
    """就绪副本数对时间积分，近似这一轮用掉的 pod 秒数。"""
    return sum(a["ready"] * (b["elapsed"] - a["elapsed"]) for a, b in zip(timeline, timeline[1:]))


def summarize(results: list[dict], timeline: list[dict[str, float]], expected: int) -> dict[str, float]:
    waits = [r["started_at"] - r["enqueued_at"] for r in results]
    first = min(r["enqueued_at"] for r in results)
    return {
        "完成数": len({r["id"] for r in results}),
        "丢失数": expected - len({r["id"] for r in results}),
        "排队 P50 秒": round(percentile(waits, 50), 1),
        "排队 P95 秒": round(percentile(waits, 95), 1),
        "全部做完用时 秒": round(max(r["finished_at"] for r in results) - first, 1),
        "最多就绪副本": int(max(t["ready"] for t in timeline)),
        "干过活的 worker 数": len({r["worker"] for r in results}),
        "pod 秒数": round(replica_seconds(timeline)),
    }


def step_path(points: list[tuple[float, float]], sx: float, sy: float, x0: float, y0: float) -> str:
    path = ""
    last_y = 0.0
    for i, (x, y) in enumerate(points):
        px, py = x0 + x * sx, y0 - y * sy
        path += f"M{px:.1f},{py:.1f}" if i == 0 else f"L{px:.1f},{last_y:.1f}L{px:.1f},{py:.1f}"
        last_y = py
    return path


def render_svg(timeline: list[dict[str, float]], title: str) -> str:
    """左轴排队任务数（灰），右轴就绪副本数（蓝）。"""
    width, height, left, top = 760, 320, 50, 40
    plot_w, plot_h = 640, 220
    x_max = max(t["elapsed"] for t in timeline) or 1
    q_max = max(t["queue"] for t in timeline) or 1
    r_max = max(max(t["ready"], t["desired"]) for t in timeline) or 1
    base = top + plot_h
    queue = step_path([(t["elapsed"], t["queue"]) for t in timeline], plot_w / x_max, plot_h / q_max, left, base)
    ready = step_path([(t["elapsed"], t["ready"]) for t in timeline], plot_w / x_max, plot_h / r_max, left, base)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" font-family="sans-serif" font-size="12">
<rect width="100%" height="100%" fill="white"/>
<text x="{left}" y="22" font-size="15">{title}</text>
<path d="M{left},{top}V{base}H{left + plot_w}V{top}" fill="none" stroke="#999"/>
<path d="{queue}" fill="none" stroke="#888" stroke-width="2"/>
<path d="{ready}" fill="none" stroke="#1f5fbf" stroke-width="2"/>
<text x="{left - 8}" y="{top + 4}" text-anchor="end" fill="#666">{q_max:.0f}</text>
<text x="{left - 8}" y="{base}" text-anchor="end" fill="#666">0</text>
<text x="{left + plot_w + 8}" y="{top + 4}" fill="#1f5fbf">{r_max:.0f}</text>
<text x="{left}" y="{base + 18}">0 秒</text>
<text x="{left + plot_w}" y="{base + 18}" text-anchor="end">{x_max:.0f} 秒</text>
<text x="{left}" y="{base + 44}" fill="#666">灰线：排队任务数（左轴）</text>
<text x="{left + 220}" y="{base + 44}" fill="#1f5fbf">蓝线：就绪副本数（右轴）</text>
</svg>
"""


def load(folder: Path) -> tuple[list[dict], list[dict[str, float]]]:
    lines = (folder / "results.jsonl").read_text().splitlines()
    results = [json.loads(line) for line in lines if line.strip()]
    with (folder / "timeline.csv").open() as handle:
        timeline = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(handle)]
    return results, timeline


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--expected", type=int, default=60)
    args = parser.parse_args()
    results, timeline = load(args.folder)
    summary = summarize(results, timeline, args.expected)
    table = "\n".join(["| 指标 | 数值 |", "|---|---|", *(f"| {k} | {v} |" for k, v in summary.items())])
    (args.folder / "summary.md").write_text(table + "\n")
    (args.folder / "timeline.svg").write_text(render_svg(timeline, args.folder.name))
    print(table)


if __name__ == "__main__":
    main()
