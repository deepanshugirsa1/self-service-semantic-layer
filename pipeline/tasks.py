"""Pipeline tasks for the governed semantic layer.

Each function is an idempotent step that the Airflow DAG calls through a
PythonOperator and that run_demo.py runs locally:

    generate_data -> dbt_build -> enforce_metric_contract -> publish_observability

dbt owns every number. An earlier version of this module recomputed the KPI mart
in pandas beside the dbt model, which meant two implementations of one metric and
no way to tell which one a dashboard was reading. The marts here are read back
out of the warehouse dbt built, never recalculated.
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DUCKDB = ROOT / "data" / "semantic.duckdb"
CONTRACT = ROOT / "contracts" / "subscriptions_contract.yaml"
METRICS = ROOT / "semantic_layer" / "metrics.yaml"
RUN_RESULTS = ROOT / "target" / "run_results.json"
ARTIFACTS = ROOT / "artifacts"
ARTIFACTS.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
def generate_data() -> dict:
    import sys

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from data.generate_data import generate

    summary = generate()
    (RAW / "_manifest.json").write_text(
        json.dumps({"loaded_at": datetime.now(timezone.utc).isoformat(), **summary}, indent=2)
    )
    return summary


# ---------------------------------------------------------------------------
def dbt_build(target: str = "local", select: str | None = None,
              state: str | None = None, defer: bool = False) -> dict:
    """Run dbt. `select` plus `state` plus `defer` is the slim-CI path."""
    command = ["dbt", "build", "--target", target]
    if select:
        command += ["--select", select]
    if state:
        command += ["--state", state]
    if defer:
        command += ["--defer", "--favor-state"]

    completed = subprocess.run(
        command, cwd=ROOT, text=True, capture_output=True,
        env={**_env(), "DBT_PROFILES_DIR": str(ROOT)},
    )
    print(completed.stdout[-4000:])
    if completed.returncode != 0:
        print(completed.stderr[-2000:])
    return {"command": " ".join(command), "returncode": completed.returncode}


def _env() -> dict:
    import os

    return dict(os.environ)


# ---------------------------------------------------------------------------
def enforce_metric_contract() -> dict:
    """Registry validation plus the mart audit. Raises if the contract is broken."""
    import sys

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tools import metric_contract as mc

    doc = mc.load_registry()
    registry_problems = mc.validate(doc)
    mart_problems = mc.audit_marts(doc, mc.declared_mart_metrics())

    statuses: dict[str, int] = {}
    for metric in doc["metrics"]:
        statuses[metric.get("status", "unknown")] = statuses.get(metric.get("status", "unknown"), 0) + 1

    result = {
        "registry_problems": registry_problems,
        "mart_problems": mart_problems,
        "metrics_by_status": statuses,
        "passed": not registry_problems and not mart_problems,
    }
    (ARTIFACTS / "contract_checks.json").write_text(json.dumps(result, indent=2))
    if not result["passed"]:
        raise RuntimeError(f"metric contract failed: {registry_problems + mart_problems}")
    return result


# ---------------------------------------------------------------------------
def _dbt_run_summary() -> dict:
    if not RUN_RESULTS.exists():
        return {"nodes": 0, "passed": 0, "failed": 0, "elapsed_seconds": 0.0}
    results = json.loads(RUN_RESULTS.read_text())
    nodes = results.get("results", [])
    failed = [n for n in nodes if n.get("status") in ("error", "fail")]
    return {
        "nodes": len(nodes),
        "passed": len(nodes) - len(failed),
        "failed": len(failed),
        "failed_nodes": [n.get("unique_id") for n in failed],
        "elapsed_seconds": round(results.get("elapsed_time", 0.0), 2),
    }


def _read_marts() -> dict:
    """Read headline numbers back out of the warehouse dbt built."""
    import duckdb

    if not DUCKDB.exists():
        return {}
    con = duckdb.connect(str(DUCKDB), read_only=True)
    try:
        latest = con.execute(
            "select date_day, mrr, arr, active_customers, arpu from mart_mrr_daily "
            "order by date_day desc limit 1"
        ).fetchone()
        months = con.execute("select count(*) from mart_mrr_movement_monthly").fetchone()[0]
        cohorts = con.execute("select count(*) from mart_retention_cohort").fetchone()[0]
        nrr = con.execute(
            "select net_revenue_retention from mart_mrr_movement_monthly "
            "order by date_month desc limit 1 offset 1"
        ).fetchone()
        daily_rows = con.execute("select count(*) from int_customer_daily").fetchone()[0]
    finally:
        con.close()

    return {
        "as_of": str(latest[0]) if latest else None,
        "mrr": round(latest[1], 2) if latest else None,
        "arr": round(latest[2], 2) if latest else None,
        "active_customers": latest[3] if latest else None,
        "arpu": round(latest[4], 2) if latest and latest[4] is not None else None,
        "months_modelled": months,
        "cohorts_reported": cohorts,
        "customer_days_modelled": daily_rows,
        "latest_full_month_nrr": round(nrr[0], 4) if nrr and nrr[0] is not None else None,
    }


def compute_freshness() -> dict:
    contract = yaml.safe_load(CONTRACT.read_text())
    sla_hours = float(contract.get("freshness_sla_hours", 24))
    manifest = json.loads((RAW / "_manifest.json").read_text())
    loaded_at = datetime.fromisoformat(manifest["loaded_at"])
    age_hours = (datetime.now(timezone.utc) - loaded_at).total_seconds() / 3600
    return {
        "loaded_at": manifest["loaded_at"],
        "age_hours": round(age_hours, 3),
        "sla_hours": sla_hours,
        "status": "PASS" if age_hours <= sla_hours else "FAIL",
    }


def build_observability_report() -> dict:
    registry = yaml.safe_load(METRICS.read_text())
    contract_result = json.loads((ARTIFACTS / "contract_checks.json").read_text())
    dbt_summary = _dbt_run_summary()
    freshness = compute_freshness()
    marts = _read_marts()

    checks = [
        {"check": "metric registry complete", "passed": not contract_result["registry_problems"]},
        {"check": "marts serve only officialized metrics", "passed": not contract_result["mart_problems"]},
        {"check": "dbt build and tests", "passed": dbt_summary["failed"] == 0},
        {"check": f"source freshness within {freshness['sla_hours']}h", "passed": freshness["status"] == "PASS"},
    ]
    passed = sum(1 for c in checks if c["passed"])

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {"name": "subscriptions", "rows": marts.get("customer_days_modelled", 0),
                    "columns": ["date_day", "customer_id", "plan", "mrr", "is_active"]},
        "freshness": freshness,
        "quality": {
            "pass_rate": round(passed / len(checks), 4),
            "passed": passed,
            "failed": len(checks) - passed,
            "checks": checks,
        },
        "dbt": dbt_summary,
        "marts": marts,
        "semantic_layer": {
            "metrics_registered": len(registry.get("metrics", [])),
            "by_status": contract_result["metrics_by_status"],
        },
        "overall_status": "HEALTHY" if passed == len(checks) else "DEGRADED",
    }
    (ARTIFACTS / "observability_report.json").write_text(json.dumps(report, indent=2))
    _write_html(report)
    return report


def _write_html(report: dict) -> None:
    def badge(ok: bool) -> str:
        color = "#1a7f37" if ok else "#cf222e"
        return (f'<span style="color:#fff;background:{color};padding:2px 8px;'
                f'border-radius:4px;">{"PASS" if ok else "FAIL"}</span>')

    q, fresh, marts = report["quality"], report["freshness"], report["marts"]
    rows = "".join(
        f"<tr><td>{c['check']}</td><td>{badge(c['passed'])}</td></tr>" for c in q["checks"]
    )
    status = report["semantic_layer"]["by_status"]
    html = f"""<!doctype html><html><head><meta charset="utf-8">
<title>Semantic Layer Observability</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#111}}
h1{{font-size:20px}} table{{border-collapse:collapse;width:100%;margin-top:8px}}
td,th{{border:1px solid #ddd;padding:6px 10px;text-align:left;font-size:13px}}
.kpi{{display:inline-block;margin-right:24px}}</style></head><body>
<h1>Governed Semantic Layer &mdash; Observability</h1>
<p>Generated {report['generated_at']} &middot; Overall: <b>{report['overall_status']}</b></p>
<div class="kpi">MRR as of {marts.get('as_of')}: <b>${marts.get('mrr', 0):,.0f}</b></div>
<div class="kpi">Active customers: <b>{marts.get('active_customers')}</b></div>
<div class="kpi">Officialized metrics: <b>{status.get('active', 0)}</b>
  (proposed {status.get('proposed', 0)}, deprecated {status.get('deprecated', 0)})</div>
<div class="kpi">dbt nodes: <b>{report['dbt']['passed']}/{report['dbt']['nodes']}</b></div>
<div class="kpi">Freshness: <b>{fresh['age_hours']}h</b> / SLA {fresh['sla_hours']}h
  {badge(fresh['status'] == 'PASS')}</div>
<h2>Gates</h2>
<table><tr><th>Check</th><th>Status</th></tr>{rows}</table>
</body></html>"""
    (ARTIFACTS / "observability.html").write_text(html)


def run_all() -> dict:
    generate_data()
    dbt_build()
    enforce_metric_contract()
    return build_observability_report()
