"""Tests for the metric contract gate.

The gate is the thing standing between an analyst and a silently redefined
number, so its failure modes are worth more test coverage than the models are.
"""
from __future__ import annotations

import textwrap

import pytest

from tools import metric_contract as mc


def registry(body: str) -> dict:
    return mc.load_registry(textwrap.dedent(body))


COMPLETE = """
    version: 2
    metrics:
      - name: mrr
        status: active
        version: 1
        owner: data-eng
        description: Monthly recurring revenue.
        grain: date
        aggregation: sum
        expression: sum(active_mrr)
        filters: [is_internal = false]
        null_handling: zero yields 0
        edge_cases: [a downgrade to zero is churn]
        changelog: [v1 initial definition.]
"""


# ---------------------------------------------------------------- validate ---
def test_complete_active_metric_passes():
    assert mc.validate(registry(COMPLETE)) == []


def test_active_metric_missing_grain_fails():
    doc = registry(COMPLETE.replace("        grain: date\n", ""))
    problems = mc.validate(doc)
    assert any("grain" in p for p in problems)


def test_proposed_metric_may_be_incomplete():
    doc = registry("""
        version: 2
        metrics:
          - name: cac
            status: proposed
            owner: analytics
            description: No spend source modelled yet.
    """)
    assert mc.validate(doc) == []


def test_deprecated_without_replacement_fails():
    doc = registry("""
        version: 2
        metrics:
          - name: churn_rate
            status: deprecated
            owner: data-eng
            description: Ambiguous.
    """)
    assert any("replaced_by" in p for p in mc.validate(doc))


def test_replaced_by_must_point_at_a_real_metric():
    doc = registry("""
        version: 2
        metrics:
          - name: churn_rate
            status: deprecated
            owner: data-eng
            replaced_by: does_not_exist
            description: Ambiguous.
    """)
    assert any("not a metric" in p for p in mc.validate(doc))


def test_version_without_matching_changelog_fails():
    doc = registry(COMPLETE.replace("version: 1\n        owner", "version: 3\n        owner"))
    assert any("changelog" in p for p in mc.validate(doc))


def test_duplicate_metric_names_fail():
    doc = registry(COMPLETE + COMPLETE.split("metrics:")[1])
    assert any("more than once" in p for p in mc.validate(doc))


# ------------------------------------------------------------- audit-marts ---
def test_mart_serving_proposed_metric_fails():
    doc = registry("""
        version: 2
        metrics:
          - name: cac
            status: proposed
            owner: analytics
            description: Not ready.
    """)
    problems = mc.audit_marts(doc, {"mart_exec_summary": ["cac"]})
    assert any("only proposed" in p for p in problems)


def test_mart_serving_unknown_metric_fails():
    problems = mc.audit_marts(registry(COMPLETE), {"mart_x": ["invented_metric"]})
    assert any("not in the registry" in p for p in problems)


def test_mart_serving_active_metric_passes():
    assert mc.audit_marts(registry(COMPLETE), {"mart_mrr_daily": ["mrr"]}) == []


# -------------------------------------------------------------------- diff ---
def test_changing_expression_without_version_bump_fails():
    base = registry(COMPLETE)
    head = registry(COMPLETE.replace("sum(active_mrr)", "sum(active_mrr) - sum(refunds)"))
    problems = mc.diff(base, head)
    assert any("version is still" in p for p in problems)


def test_changing_expression_with_version_bump_and_changelog_passes():
    base = registry(COMPLETE)
    head = registry(
        COMPLETE
        .replace("sum(active_mrr)", "sum(active_mrr) - sum(refunds)")
        .replace("version: 1", "version: 2")
        .replace("changelog: [v1 initial definition.]",
                 "changelog: [v1 initial definition., v2 net of refunds.]")
    )
    assert mc.diff(base, head) == []


def test_changing_description_only_needs_no_bump():
    base = registry(COMPLETE)
    head = registry(COMPLETE.replace("Monthly recurring revenue.", "MRR from paid plans."))
    assert mc.diff(base, head) == []


def test_removing_a_metric_fails():
    base = registry(COMPLETE)
    head = registry("version: 2\nmetrics: []\n")
    assert any("removed from the registry" in p for p in mc.diff(base, head))


def test_demoting_active_to_proposed_fails():
    base = registry(COMPLETE)
    head = registry(COMPLETE.replace("status: active", "status: proposed"))
    assert any("un-officialized" in p for p in mc.diff(base, head))


def test_version_bump_without_changelog_entry_fails():
    base = registry(COMPLETE)
    head = registry(
        COMPLETE
        .replace("sum(active_mrr)", "sum(gross_mrr)")
        .replace("version: 1", "version: 2")
    )
    assert any("changelog entry" in p for p in mc.diff(base, head))


# --------------------------------------------------- the shipped registry ----
def test_shipped_registry_is_valid():
    assert mc.validate(mc.load_registry()) == []


def test_shipped_marts_serve_only_officialized_metrics():
    doc = mc.load_registry()
    assert mc.audit_marts(doc, mc.declared_mart_metrics()) == []


def test_every_shipped_mart_declares_its_metrics():
    served = mc.declared_mart_metrics()
    assert set(served) >= {
        "mart_mrr_daily",
        "mart_kpi_daily",
        "mart_mrr_movement_monthly",
        "mart_retention_cohort",
    }
