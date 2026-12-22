"""Airflow DAG for the governed semantic layer.

Daily pipeline: generate -> dbt build -> enforce the metric contract -> publish
the observability report. Retries and a freshness SLA make reliability
enforceable rather than aspirational.

The `airflow` import is guarded so the module also imports cleanly in CI /
local environments without a scheduler installed; the task callables live in
`pipeline.tasks` and are unit-testable on their own.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.tasks import (  # noqa: E402
    build_observability_report,
    dbt_build,
    enforce_metric_contract,
    generate_data,
)

DEFAULT_ARGS = {
    "owner": "data-platform",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "sla": timedelta(hours=6),
}

try:
    from airflow import DAG
    from airflow.operators.python import PythonOperator

    with DAG(
        dag_id="semantic_layer_daily",
        description="Foundational semantic-layer build with freshness + quality gates",
        start_date=datetime(2026, 1, 1),
        schedule="@daily",
        catchup=False,
        default_args=DEFAULT_ARGS,
        tags=["semantic-layer", "data-quality", "observability"],
    ) as dag:
        t_generate = PythonOperator(task_id="generate_data", python_callable=generate_data)
        t_build = PythonOperator(task_id="dbt_build", python_callable=dbt_build)
        t_contract = PythonOperator(
            task_id="enforce_metric_contract", python_callable=enforce_metric_contract
        )
        t_observability = PythonOperator(
            task_id="publish_observability", python_callable=build_observability_report
        )

        t_generate >> t_build >> t_contract >> t_observability
except ImportError:  # airflow not installed (CI / local) — tasks still importable
    dag = None
