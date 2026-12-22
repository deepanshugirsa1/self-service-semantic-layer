"""Metric contract gate.

A metric definition is a contract. Changing a metric's description is editorial;
changing its grain, aggregation, expression or filters changes a number someone
has already put in a board deck. This gate makes the second kind of change
impossible to ship silently.

Three commands, all of which exit non-zero on a breach so CI fails the pull
request rather than reporting afterwards:

  validate      the registry is internally consistent and every officialized
                metric is completely specified
  audit-marts   no mart serves a metric that is not officialized
  diff          compare against a base git ref and require a version bump plus a
                changelog entry for any change that moves a number

Run `python -m tools.metric_contract <command> --help` for options.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml

REGISTRY = Path("semantic_layer/metrics.yaml")
SCHEMA_FILES = [Path("models/schema.yml")]

# Fields that define what the number IS. Changing any of them changes the number.
SEMANTIC_FIELDS = ("grain", "aggregation", "expression", "filters", "null_handling")

# Every officialized metric must carry all of these.
REQUIRED_WHEN_ACTIVE = (
    "grain",
    "aggregation",
    "expression",
    "filters",
    "null_handling",
    "edge_cases",
    "owner",
    "version",
)

VALID_STATUS = {"active", "proposed", "deprecated"}


class Failure(Exception):
    pass


def load_registry(text: str | None = None) -> dict:
    raw = text if text is not None else REGISTRY.read_text()
    doc = yaml.safe_load(raw) or {}
    if "metrics" not in doc:
        raise Failure("registry has no `metrics` key")
    return doc


def by_name(doc: dict) -> dict:
    return {m["name"]: m for m in doc["metrics"]}


# ---------------------------------------------------------------- validate ---
def validate(doc: dict) -> list[str]:
    problems: list[str] = []
    seen: set[str] = set()

    for metric in doc["metrics"]:
        name = metric.get("name")
        if not name:
            problems.append("a metric has no name")
            continue
        if name in seen:
            problems.append(f"{name}: defined more than once")
        seen.add(name)

        status = metric.get("status")
        if status not in VALID_STATUS:
            problems.append(f"{name}: status {status!r} is not one of {sorted(VALID_STATUS)}")
            continue

        if status == "active":
            missing = [f for f in REQUIRED_WHEN_ACTIVE if not metric.get(f)]
            if missing:
                problems.append(
                    f"{name}: officialized but missing {', '.join(missing)}. "
                    "Either complete the definition or mark it proposed."
                )
            version = metric.get("version")
            if isinstance(version, int) and version >= 1:
                changelog = metric.get("changelog") or []
                if len(changelog) < version:
                    problems.append(
                        f"{name}: at version {version} but the changelog has "
                        f"{len(changelog)} entries. Every version needs its line."
                    )
            elif version is not None:
                problems.append(f"{name}: version must be an integer of at least 1")

        if status == "deprecated":
            replacement = metric.get("replaced_by")
            if not replacement:
                problems.append(
                    f"{name}: deprecated without `replaced_by`. Something downstream "
                    "references it and needs somewhere to go."
                )
            elif replacement not in {m["name"] for m in doc["metrics"]}:
                problems.append(f"{name}: replaced_by {replacement!r} is not a metric in the registry")

    return problems


# ------------------------------------------------------------- audit-marts ---
def declared_mart_metrics(schema_paths=SCHEMA_FILES) -> dict[str, list[str]]:
    """Metrics each model claims to serve, from `meta: metrics:` in schema.yml."""
    served: dict[str, list[str]] = {}
    for path in schema_paths:
        if not path.exists():
            continue
        doc = yaml.safe_load(path.read_text()) or {}
        for model in doc.get("models", []) or []:
            metrics = ((model.get("config") or {}).get("meta") or {}).get("metrics")
            if metrics is None:
                metrics = (model.get("meta") or {}).get("metrics")
            if metrics:
                served[model["name"]] = list(metrics)
    return served


def audit_marts(doc: dict, served: dict[str, list[str]]) -> list[str]:
    problems: list[str] = []
    registry = by_name(doc)
    for model, metrics in served.items():
        for metric in metrics:
            entry = registry.get(metric)
            if entry is None:
                problems.append(
                    f"{model}: serves {metric!r}, which is not in the registry. "
                    "A mart cannot invent a metric."
                )
            elif entry.get("status") == "proposed":
                problems.append(
                    f"{model}: serves {metric!r}, which is only proposed. "
                    "Officialize it or stop publishing it."
                )
            elif entry.get("status") == "deprecated":
                problems.append(
                    f"{model}: serves deprecated {metric!r}; move to "
                    f"{entry.get('replaced_by')!r}."
                )
    return problems


# -------------------------------------------------------------------- diff ---
def git_show(ref: str, path: str) -> str | None:
    try:
        return subprocess.run(
            ["git", "show", f"{ref}:{path}"],
            capture_output=True, text=True, check=True,
        ).stdout
    except subprocess.CalledProcessError:
        return None


def diff(base_doc: dict, head_doc: dict) -> list[str]:
    problems: list[str] = []
    base, head = by_name(base_doc), by_name(head_doc)

    for name, before in base.items():
        after = head.get(name)

        if after is None:
            problems.append(
                f"{name}: removed from the registry. Mark it deprecated with a "
                "`replaced_by` instead, so anything referencing it has a path forward."
            )
            continue

        if before.get("status") == "active" and after.get("status") == "proposed":
            problems.append(
                f"{name}: moved from active to proposed. An officialized metric is "
                "deprecated, never un-officialized."
            )

        if before.get("status") != "active":
            continue

        changed = [f for f in SEMANTIC_FIELDS if before.get(f) != after.get(f)]
        if not changed:
            continue

        before_v = before.get("version") or 0
        after_v = after.get("version") or 0
        if after_v <= before_v:
            problems.append(
                f"{name}: {', '.join(changed)} changed, which changes the number, "
                f"but version is still {after_v}. Bump it."
            )
        if len(after.get("changelog") or []) <= len(before.get("changelog") or []):
            problems.append(
                f"{name}: {', '.join(changed)} changed without a changelog entry "
                "saying what moved and why."
            )

    return problems


# -------------------------------------------------------------------- cli ----
def report(title: str, problems: list[str]) -> int:
    if not problems:
        print(f"{title}: PASS")
        return 0
    print(f"{title}: FAIL ({len(problems)})")
    for problem in problems:
        print(f"  - {problem}")
    return 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate")
    sub.add_parser("audit-marts")
    d = sub.add_parser("diff")
    d.add_argument("--base", default="origin/main", help="git ref to compare against")
    sub.add_parser("all").add_argument("--base", default="origin/main")
    args = parser.parse_args(argv)

    try:
        head_doc = load_registry()
    except Failure as exc:
        print(f"registry: FAIL\n  - {exc}")
        return 1

    status = 0
    if args.command in ("validate", "all"):
        status |= report("metric registry", validate(head_doc))
    if args.command in ("audit-marts", "all"):
        status |= report("mart metric audit", audit_marts(head_doc, declared_mart_metrics()))
    if args.command in ("diff", "all"):
        base_text = git_show(args.base, str(REGISTRY))
        if base_text is None:
            print(f"metric contract diff: SKIP (no {REGISTRY} at {args.base})")
        else:
            status |= report("metric contract diff", diff(load_registry(base_text), head_doc))
    return status


if __name__ == "__main__":
    sys.exit(main())
