from tools import run_health


RESULTS = {
    "elapsed_time": 12.5,
    "results": [
        {"unique_id": "model.p.mart_mrr_daily", "status": "success", "execution_time": 3.2},
        {"unique_id": "test.p.assert_ties",     "status": "fail",    "execution_time": 0.4},
        {"unique_id": "model.p.stg_customers",  "status": "success", "execution_time": 0.1},
    ],
}


def test_counts_and_elapsed():
    s = run_health.summarise(RESULTS)
    assert s["total"] == 3
    assert s["elapsed_seconds"] == 12.5
    assert s["counts"]["success"] == 2


def test_failures_are_surfaced():
    s = run_health.summarise(RESULTS)
    assert [f["name"] for f in s["failures"]] == ["assert_ties"]


def test_slowest_is_ordered():
    s = run_health.summarise(RESULTS, slow_top=2)
    assert [n["name"] for n in s["slowest"]] == ["mart_mrr_daily", "assert_ties"]


def test_markdown_reports_failure_state():
    md = run_health.to_markdown(run_health.summarise(RESULTS))
    assert "1 failing" in md
    assert "assert_ties" in md


def test_markdown_reports_green():
    green = {"elapsed_time": 1.0, "results": [
        {"unique_id": "model.p.a", "status": "success", "execution_time": 1.0}]}
    assert "green" in run_health.to_markdown(run_health.summarise(green))
