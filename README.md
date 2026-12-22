# Governed Semantic Layer, and the CI that keeps it governed

A metric definition is a contract. Most semantic layers store the definition and
then let anyone change it in a pull request that looks like a one-line diff, which
is how a number in a board deck quietly becomes a different number with the same
name. This repo is the other half: the registry, the marts that serve it, and the
continuous integration that refuses a change which moves a number without saying so.

The dbt project is deliberately ordinary. The developer experience around it is
the point.

## The gate

`semantic_layer/metrics.yaml` carries 19 metrics: **14 officialized, 4 proposed,
1 deprecated**. Three rules are enforced in CI on every pull request.

**An officialized metric is completely specified.** `status: active` requires
grain, aggregation, expression, filters, null handling, edge cases, an owner and a
version. A metric that cannot answer "at what grain, and what happens when the
denominator is zero" is `proposed`, and a proposed metric may not be published.

**Changing what a number means requires saying so.** The gate diffs the registry
against the pull request's base. If `grain`, `aggregation`, `expression`,
`filters` or `null_handling` changed on an active metric, the build fails unless
the version is bumped and a changelog line explains what moved. Rewording a
description is free; changing the number is not.

**Nothing leaves by the back door.** Deleting a metric fails: deprecate it and
name a `replaced_by`, because something downstream references it. Demoting an
active metric back to proposed fails for the same reason.

Caught, with the message the author sees:

```
$ python -m tools.metric_contract diff --base origin/main
metric contract diff: FAIL (2)
  - mrr: expression changed, which changes the number, but version is still 2. Bump it.
  - mrr: expression changed without a changelog entry saying what moved and why.

$ python -m tools.metric_contract diff --base origin/main
metric contract diff: FAIL (1)
  - arpu: removed from the registry. Mark it deprecated with a `replaced_by`
    instead, so anything referencing it has a path forward.

$ python -m tools.metric_contract audit-marts
mart metric audit: FAIL (1)
  - mart_mrr_daily: serves 'cac', which is only proposed. Officialize it or stop
    publishing it.
```

Each mart declares the metrics it serves in `models/schema.yml` under
`config.meta.metrics`, and the audit cross-checks those claims against the
registry. A mart cannot invent a metric and cannot publish one that is not ready.

## Slim CI

A pull request builds what changed and defers the rest to the last production
manifest, so review stays fast as the project grows:

```
$ dbt build --select state:modified+ --defer --favor-state --state .dbt_state
1 of 5 OK created sql table model main.mart_kpi_daily ......... [OK 1703 in 0.17s]
...
Done. PASS=5 WARN=0 ERROR=0 SKIP=0 TOTAL=5
```

**5 nodes instead of 43** for a one-model change. `main` publishes
`target/manifest.json` as the production state; pull requests restore it. If no
manifest is cached yet, the workflow falls back to a full build rather than
silently testing nothing.

Every pull request also builds into `pr_<number>` via the `generate_schema_name`
macro, so two open pull requests cannot write over each other's tables.

## Unit tests, so edge cases do not need production data

The registry's edge cases are asserted as dbt unit tests with fixed inputs,
which run in about a second and do not need the warehouse populated:

| Unit test | What it pins down |
|---|---|
| `downgrade_to_zero_is_churn_not_contraction` | a decrease landing on zero is churn; counting it as contraction leaves the customer in the active base forever |
| `return_after_a_gap_is_reactivation_not_new` | "new" is first-ever activation, so returning customers cannot inflate new business |
| `internal_accounts_are_excluded_from_revenue` | the `is_internal` filter is in the mart, not only in the documentation |
| `immature_cohorts_are_excluded_from_retention` | a cohort younger than the retention window is excluded, not reported as low |

Three singular tests hold the invariants that unit tests cannot see: the monthly
waterfall ties to the change in MRR, a customer holds one state per day, and plan
shares sum to one.

The waterfall test earned its place during the build. The first version of
`mart_mrr_movement_monthly` took opening MRR from the first day of the month,
which already contains that day's movements, so every month double counted them.
The test failed on 14 of 14 months and named the bug.

## Measured run

`python run_demo.py`, seed 42, DuckDB:

| | |
|---|---|
| Customers / events generated | 2,000 / 5,417 |
| Customer-days modelled | **430,773** |
| dbt nodes | **43 PASS, 0 errors** (8 models, 31 data tests, 4 unit tests) |
| Gate tests | **24 pytest passing** |
| MRR as of 2026-11-30 | $605,201 across 1,542 active customers |
| ARPU | $392.48 |
| Latest full month NRR | 0.9862 |
| Months modelled / cohorts reported | 14 / 13 |

The generator plants the situations the registry calls an edge case, because a
documented edge case that is never exercised is a comment: 52 internal accounts,
205 downgrades that land on zero, 548 reactivations, and 141 customers whose
cohort is too young to retain.

## Layout

```
semantic_layer/metrics.yaml   the registry; this file is the contract
tools/metric_contract.py      validate, audit-marts, diff against a base ref
tools/run_health.py           run_results.json into a readable CI summary
models/staging/               customers, subscription events
models/intermediate/          daily customer state, movement classification
models/marts/                 mrr daily, kpi by plan, monthly waterfall, retention
dbt_tests/                    three singular invariants
macros/generate_schema_name   per pull request schemas
tests/                        24 pytest tests over the gate itself
.github/workflows/ci.yml      full build on main, slim build on pull requests
```

## Run it

```bash
pip install -r requirements.txt
python run_demo.py                            # generate, build, gate, report
python -m pytest tests -q                     # 24 tests over the gate
python -m tools.metric_contract all --base HEAD
streamlit run observability/dashboard.py
```

## Engine and target, stated plainly

**DuckDB is the engine here and in CI**, so the whole project is reproducible
without a warehouse account. `profiles.yml` also carries a `ci` target used by
the workflow. The models are ordinary SQL and the Redshift and Snowflake wiring
described in `docs/ROADMAP.md` is **not exercised**; this README will not claim
otherwise.

The data is synthetic and deterministic. The numbers above reproduce exactly at
seed 42; they describe a generated book of business, not a real one.

The `lookml/` directory is a BI serving layer over `mart_kpi_daily`, written and
reviewed, **never run against a Looker instance**.
