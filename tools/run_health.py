"""Turn dbt's run_results.json into something a person reads without opening it.

CI posts this as a job summary. The point is that a build which passed is not
automatically a build that is fine: a model whose runtime has doubled, or a test
that is now the slowest thing in the project, is worth seeing before it becomes
an incident.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RESULTS = Path("target/run_results.json")


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def summarise(results: dict, slow_top: int = 5) -> dict:
    nodes = []
    counts: dict[str, int] = {}
    for item in results.get("results", []):
        status = item.get("status", "unknown")
        counts[status] = counts.get(status, 0) + 1
        nodes.append({
            "name": item.get("unique_id", "").split(".")[-1],
            "kind": item.get("unique_id", "").split(".")[0],
            "status": status,
            "seconds": round(item.get("execution_time", 0.0), 3),
        })

    failures = [n for n in nodes if n["status"] in ("error", "fail")]
    slowest = sorted(nodes, key=lambda n: n["seconds"], reverse=True)[:slow_top]
    return {
        "total": len(nodes),
        "counts": counts,
        "elapsed_seconds": round(results.get("elapsed_time", 0.0), 2),
        "failures": failures,
        "slowest": slowest,
    }


def to_markdown(summary: dict) -> str:
    counts = summary["counts"]
    ok = counts.get("success", 0) + counts.get("pass", 0)
    bad = counts.get("error", 0) + counts.get("fail", 0)
    headline = "green" if bad == 0 else f"{bad} failing"

    lines = [
        f"## dbt run health: {headline}",
        "",
        f"- {summary['total']} nodes in {summary['elapsed_seconds']}s",
        f"- {ok} passed, {bad} failed, {counts.get('skipped', 0)} skipped",
        "",
    ]

    if summary["failures"]:
        lines.append("### Failures")
        for node in summary["failures"]:
            lines.append(f"- `{node['name']}` ({node['kind']}) — {node['status']}")
        lines.append("")

    lines.append("### Slowest nodes")
    for node in summary["slowest"]:
        lines.append(f"- `{node['name']}` — {node['seconds']}s")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--out", type=Path, help="also write the markdown here")
    args = parser.parse_args(argv)

    if not args.results.exists():
        print(f"run health: SKIP (no {args.results})")
        return 0

    summary = summarise(load(args.results))
    markdown = to_markdown(summary)
    print(markdown)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(markdown)
    return 1 if summary["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
