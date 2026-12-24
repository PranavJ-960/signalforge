"""Independent accounting, period, uncertainty and API research checks."""

import json
import math
from copy import deepcopy
from datetime import date, timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from signalforge.app import create_app
from signalforge.data import demo_rows
from signalforge.engine import ENGINE_VERSION, RunConfig, backtest
from signalforge.research import bootstrap_intervals, drawdowns, period_metrics, trade_ledger


def ledger_series():
    net = [0, -.01, .1, -.01, -.01, -.1, -.01, -.01]
    positions = [0, 1, 1, 0, 1, 1, 0, 1]
    equity, series = 100.0, []
    for i, value in enumerate(net):
        prior, equity = equity, equity * (1 + value)
        series.append({"date": (date(2024, 1, 1) + timedelta(days=i)).isoformat(), "return": value,
                       "equity": equity, "position": positions[i], "benchmark": 100.0,
                       "transaction_cost": prior * .01 if i in (1, 3, 4, 6, 7) else 0.0})
    return series


def test_trade_ledger_includes_both_costs_and_keeps_open_trade_separate():
    series = ledger_series()
    trades = trade_ledger(series, 100)
    assert [t["status"] for t in trades] == ["closed", "closed", "open"]
    assert trades[0]["pnl"] == pytest.approx(7.811)
    assert trades[1]["pnl"] == pytest.approx(-12.71199501)
    assert trades[-1]["exit_cost"] is None
    assert trades[-1]["pnl"] == pytest.approx(-series[7]["transaction_cost"])
    metrics = period_metrics(series, trades, RunConfig(), 1, 8)
    assert metrics["number_of_trades"] == 2
    assert metrics["win_rate"] == .5
    assert metrics["profit_factor"] == pytest.approx(7.811 / 12.71199501)
    assert metrics["turnover"] == 5
    assert metrics["total_transaction_costs"] == sum(s["transaction_cost"] for s in series)
    assert metrics["total_return"] == pytest.approx(series[-1]["equity"] / 100 - 1)
    assert metrics["calmar"] == pytest.approx(metrics["annualized_return"] / abs(metrics["max_drawdown"]))


def test_boundary_crossing_trades_are_excluded_but_marked_returns_remain():
    series = ledger_series()
    metrics = period_metrics(series, trade_ledger(series, 100), RunConfig(), 2, 7)
    assert metrics["number_of_trades"] == 1
    assert metrics["win_rate"] == 0
    assert metrics["profit_factor"] == 0
    assert metrics["total_return"] == pytest.approx(series[6]["equity"] / series[1]["equity"] - 1)


def test_drawdown_duration_resets_on_recovery_and_counts_observed_bars():
    dips, duration = drawdowns(np.array([.1, -.1, 0, 1 / .9 - 1, -.2]))
    np.testing.assert_allclose(dips, [0, -.1, -.1, 0, -.2], atol=1e-15)
    assert duration == [0, 1, 2, 0, 1]


def test_bootstrap_is_seeded_and_preserves_global_numpy_rng():
    config = RunConfig(bootstrap_samples=100, bootstrap_block=3)
    values = np.array([.01, -.02, .03, 0, -.01, .01] * 5)
    state = np.random.get_state()
    first = bootstrap_intervals(values, config, seed=42)
    second = bootstrap_intervals(values, config, seed=42)
    assert first == second
    assert first != bootstrap_intervals(values, config, seed=43)
    np.testing.assert_array_equal(state[1], np.random.get_state()[1])
    assert state[2:] == np.random.get_state()[2:]
    assert first["total_return"]["lower"] <= first["total_return"]["upper"]
    assert first["sharpe"]["defined_replicates"] <= 100


def test_constant_bootstrap_has_exact_return_bounds_and_undefined_sharpe():
    ci = bootstrap_intervals(np.zeros(20), RunConfig(bootstrap_samples=100), seed=0)
    assert ci["total_return"] == {"lower": 0, "upper": 0}
    assert ci["sharpe"] == {"lower": None, "upper": None, "defined_replicates": 0}
    json.dumps(ci, allow_nan=False)


def test_one_full_length_block_reproduces_the_observed_total_return():
    values = np.array([.01, -.02, .03, 0, -.01, .01])
    ci = bootstrap_intervals(values, RunConfig(bootstrap_block=6, bootstrap_samples=100), seed=8)
    expected = math.prod(1 + float(x) for x in values) - 1
    assert ci["total_return"]["lower"] == pytest.approx(expected)
    assert ci["total_return"]["upper"] == pytest.approx(expected)


@pytest.mark.parametrize("values", [[], [0], [0, -1], [0, float("inf")], [[.1, .2]]])
def test_bootstrap_rejects_invalid_input(values):
    with pytest.raises(ValueError):
        bootstrap_intervals(np.array(values), RunConfig(), seed=1)


@pytest.mark.parametrize("config", [{"train_fraction": .8, "validation_fraction": .2}, {"random_seed": -1}, {"bootstrap_samples": 99}, {"bootstrap_samples": 2001}, {"rolling_window": 4}, {"symbol": "<script>"}, {"evaluation_mode": "unknown"}])
def test_research_parameter_constraints(config):
    with pytest.raises(ValidationError):
        RunConfig(**config)


def test_splits_are_disjoint_cover_evaluation_and_compound_to_overall_return():
    result = backtest(demo_rows()[:250], RunConfig(symbol="SYNTH", bootstrap_samples=100))
    report = result["research"]
    spans = list(report["splits"].values())
    assert spans[0]["start_index"] == 21
    assert spans[-1]["end_index_exclusive"] == 250
    assert spans[0]["end_index_exclusive"] == spans[1]["start_index"]
    assert spans[1]["end_index_exclusive"] == spans[2]["start_index"]
    assert sum(s["metrics"]["bars"] for s in spans) == report["metrics"]["bars"]
    assert math.prod(1 + s["metrics"]["total_return"] for s in spans) - 1 == pytest.approx(report["metrics"]["total_return"])
    assert report["out_of_sample"]["metrics"] == spans[-1]["metrics"]
    assert report["dataset"]["symbol"] == "SYNTH"
    assert report["random_seed"] == 42
    assert report["environment"]["python"]
    assert report["engine_version"] == ENGINE_VERSION


def test_rolling_uses_only_past_evaluation_bars_and_monthly_returns_reconcile():
    result = backtest(demo_rows()[:200], RunConfig(rolling_window=5))
    r = result["research"]
    assert all(row["volatility"] is None for row in r["rolling"][:4])
    for offset in (4, 20, 100):
        returns = np.array([s["return"] for s in result["series"][21 + offset - 4:21 + offset + 1]])
        assert r["rolling"][offset]["volatility"] == pytest.approx(returns.std(ddof=1) * math.sqrt(252))
        expected = returns.mean() / returns.std(ddof=1) * math.sqrt(252) if returns.std(ddof=1) > 1e-12 else None
        assert r["rolling"][offset]["sharpe"] == (pytest.approx(expected) if expected is not None else None)
    assert math.prod(1 + m["total_return"] for m in r["monthly_returns"]) - 1 == pytest.approx(r["metrics"]["total_return"])
    assert math.prod(1 + m["benchmark_return"] for m in r["monthly_returns"]) - 1 == pytest.approx(r["metrics"]["benchmark_return"])


def test_warnings_cover_small_samples_exploratory_only_and_underperformance():
    rows = [{"date": (date(2024, 1, 1) + timedelta(days=i)).isoformat(), "close": 100.0} for i in range(100)]
    result = backtest(rows, RunConfig(evaluation_mode="in_sample"))
    assert result["research"]["out_of_sample"]["metrics"] is None
    assert result["research"]["splits"]["test"] is None
    assert any("Too few" in w for w in result["research"]["warnings"])
    assert any("In-sample" in w for w in result["research"]["warnings"])
    assert result["research"]["metrics"]["win_rate"] is None
    assert result["research"]["metrics"]["profit_factor"] is None
    rising = deepcopy(rows)
    for i, row in enumerate(rising): row["close"] += i
    result = backtest(rising, RunConfig(threshold=.25))
    assert any("underperforms" in w for w in result["research"]["warnings"])


def test_future_prices_cannot_alter_earlier_rolling_values_or_closed_trades():
    rows = demo_rows()[:300]
    changed = deepcopy(rows)
    for i in range(220, 300): changed[i]["close"] *= 1.5
    first, second = [backtest(data, RunConfig(strategy="ridge"))["research"] for data in (rows, changed)]
    assert [r for r in first["rolling"] if r["date"] < rows[220]["date"]] == [r for r in second["rolling"] if r["date"] < rows[220]["date"]]
    assert [t for t in first["trades"] if t["exit_index"] is not None and t["exit_index"] < 220] == [t for t in second["trades"] if t["exit_index"] is not None and t["exit_index"] < 220]


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "research.db"), base_url="http://127.0.0.1") as client:
        yield client


def test_comparison_uses_common_dates_and_persists_report_metadata(client):
    dataset = client.post("/api/datasets/demo").json()
    response = client.post("/api/comparisons", json={"name": "Compare", "dataset_id": dataset["id"], "config": {"symbol": "SYNTH", "bootstrap_samples": 100}})
    assert response.status_code == 201, response.text
    comparison = response.json()
    assert len(comparison["rows"]) == 3
    assert len({r["metrics"]["start"] for r in comparison["rows"]}) == 1
    assert len({r["out_of_sample"]["metrics"]["start"] for r in comparison["rows"]}) == 1
    assert len({r["metrics"]["benchmark_return"] for r in comparison["rows"]}) == 1
    summaries = client.get("/api/runs").json()
    assert len(summaries) == 3
    for row in comparison["rows"]:
        run = client.get(f'/api/runs/{row["run_id"]}').json()
        report = run["research"]
        assert report["comparison_id"] == comparison["id"]
        assert report["dataset"]["name"] == dataset["name"]
        assert report["dataset"]["symbol"] == "SYNTH"
        assert run["created_at"]
        download = client.get(f'/api/runs/{run["id"]}/report')
        assert download.json() == run
        assert "attachment" in download.headers["content-disposition"]
    assert "rolling" not in summaries[0]["research"]


def test_comparison_failure_saves_nothing(client):
    dataset = client.post("/api/datasets/demo").json()
    response = client.post("/api/comparisons", json={"dataset_id": dataset["id"], "config": {"train_window": 1260}})
    assert response.status_code == 422
    assert client.get("/api/runs").json() == []
    assert client.post("/api/comparisons", json={"dataset_id": "missing"}).status_code == 404
    assert client.get("/api/runs/missing/report").status_code == 404


def test_batch_persistence_rolls_back_on_invalid_second_result(client):
    dataset = client.post("/api/datasets/demo").json()
    store = client.app.state.store
    with pytest.raises(ValueError):
        store.add_runs([("first", dataset["id"], {"valid": True}), ("second", dataset["id"], {"invalid": float("nan")})])
    with store.connection() as conn:
        assert conn.execute("SELECT count(*) FROM runs").fetchone()[0] == 0


def test_initial_ml_fit_provenance_matches_feature_label_and_execution_horizon():
    rows = demo_rows()[:250]
    result = backtest(rows, RunConfig(strategy="ridge", lookback=10, train_window=60))
    fit = result["research"]["initial_fit_period"]
    assert fit["feature_start"] == rows[10]["date"]
    assert fit["feature_end"] == rows[69]["date"]
    assert fit["label_end"] == rows[71]["date"]
    assert fit["first_prediction"] == rows[71]["date"]
    assert result["metrics"]["evaluation_start"] == rows[72]["date"]


@pytest.mark.parametrize("begin", [0, 20, 181, True, 21.5])
def test_common_evaluation_start_cannot_bypass_warmup_or_minimum_history(begin):
    with pytest.raises(ValueError, match="Evaluation start"):
        backtest(demo_rows()[:200], RunConfig(), evaluation_start_index=begin)


def test_extremely_short_test_segment_warns_about_degenerate_bootstrap():
    result = backtest(demo_rows()[:60], RunConfig())
    assert any("intervals can collapse" in w for w in result["research"]["warnings"])
