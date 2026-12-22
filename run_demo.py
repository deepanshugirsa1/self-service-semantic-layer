"""End to end: generate -> dbt build -> metric contract -> observability report."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.tasks import (  # noqa: E402
    build_observability_report,
    dbt_build,
    enforce_metric_contract,
    generate_data,
)


def main() -> int:
    print("[1/4] Generating sources...")
    summary = generate_data()
    print(f"      {summary['customers']} customers, {summary['events']} events, "
          f"seed {summary['seed']}")

    print("[2/4] dbt build (models, data tests, unit tests)...")
    result = dbt_build()
    if result["returncode"] != 0:
        print("      dbt build FAILED")
        return 1

    print("[3/4] Enforcing the metric contract...")
    contract = enforce_metric_contract()
    print(f"      {contract['metrics_by_status']}")

    print("[4/4] Publishing observability report...")
    report = build_observability_report()
    marts = report["marts"]
    print(f"      overall={report['overall_status']} | "
          f"MRR ${marts['mrr']:,.0f} as of {marts['as_of']} | "
          f"{marts['active_customers']} active customers | "
          f"ARPU ${marts['arpu']:,.2f}")
    print(f"      {marts['customer_days_modelled']:,} customer-days modelled, "
          f"{marts['months_modelled']} months, {marts['cohorts_reported']} cohorts")
    print(f"      latest full month NRR: {marts['latest_full_month_nrr']}")
    print(f"      dbt: {report['dbt']['passed']}/{report['dbt']['nodes']} nodes in "
          f"{report['dbt']['elapsed_seconds']}s")
    print("\nArtifacts: artifacts/observability_report.json, artifacts/observability.html")
    print("Dashboard: streamlit run observability/dashboard.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
