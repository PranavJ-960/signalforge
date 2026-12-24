"""Numerical fixtures and temporal boundary checks for the research contract."""

import json
import math
import random
import statistics
from copy import deepcopy
from datetime import date, timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient

from signalforge import engine
from signalforge.app import create_app
from signalforge.data import demo_rows, parse_csv, validate_rows


def price_rows(prices):
    return [{"date": (date(2024, 1, 1) + timedelta(days=i)).isoformat(), "close": float(p)} for i, p in enumerate(prices)]


@pytest.mark.parametrize("strategy", ["momentum", "mean_reversion"])
def test_signal_to_fill_to_return_timing_including_exit(strategy):
    # Equal-length sign-opposite fixtures force entry at 6 and exit at 8.
    prices = ([100] * 5 + [110, 110, 90, 95] + [95] * 51) if strategy == "momentum" else ([100] * 5 + [90, 90, 110, 105] + [105] * 51)
    result = engine.backtest(price_rows(prices), engine.RunConfig(strategy=strategy, lookback=5, fee_bps=0, slippage_bps=0))
    series = result["series"]
    assert [s["signal"] for s in series[4:9]] == [0, 1, 1, 0, 0]
    assert [s["position"] for s in series[4:10]] == [0, 0, 1, 1, 0, 0]
    assert series[6]["equity"] == 100_000
    assert series[7]["return"] == pytest.approx(prices[7] / prices[6] - 1)
    assert series[8]["return"] == pytest.approx(prices[8] / prices[7] - 1)
    assert series[9]["return"] == 0
    assert result["metrics"]["final_equity"] == pytest.approx(100_000 * prices[8] / prices[6])


@pytest.mark.parametrize("fee,slippage", [(10, 0), (0, 10), (5, 5)])
def test_entry_exit_costs_and_slippage_independently(fee, slippage):
    result = engine.backtest(price_rows([100] * 5 + [110] * 55), engine.RunConfig(lookback=5, fee_bps=fee, slippage_bps=slippage))
    series = result["series"]
    assert series[6]["transaction_cost"] == pytest.approx(100)
    assert series[11]["transaction_cost"] == pytest.approx(99.9)
    assert result["metrics"]["fills"] == 2
    assert result["metrics"]["total_cost"] == pytest.approx(199.9)
    assert result["metrics"]["final_equity"] == pytest.approx(99_800.1)


@pytest.mark.parametrize("missing", ["date", "close"])
@pytest.mark.parametrize("mode", ["absent", "blank", "null"])
def test_missing_date_or_price_rejected_at_ingestion_and_engine(missing, mode):
    rows = demo_rows()[:60]
    if mode == "absent":
        del rows[15][missing]
    else:
        rows[15][missing] = "" if mode == "blank" else None
    for operation in [validate_rows, lambda r: engine.backtest(r, engine.RunConfig())]:
        with pytest.raises(ValueError, match="Row 16"):
            operation(rows)


@pytest.mark.parametrize("price", [0, -1, float("nan"), float("inf"), -float("inf"), 1e13, 1e-9, "invalid"])
def test_invalid_direct_engine_prices_are_rejected(price):
    rows = demo_rows()[:60]
    rows[15]["close"] = price
    with pytest.raises(ValueError, match="Row 16"):
        engine.backtest(rows, engine.RunConfig())


def test_duplicate_and_out_of_order_dates_are_rejected_by_engine():
    for previous in (0, 14):
        rows = demo_rows()[:60]
        rows[15]["date"] = rows[previous]["date"]
        with pytest.raises(ValueError, match="strictly increasing"):
            engine.backtest(rows, engine.RunConfig())


def test_missing_sessions_preserve_observation_semantics_without_filling():
    rows = demo_rows()[:100]
    irregular = deepcopy(rows)
    for i in range(40, len(irregular)):
        irregular[i]["date"] = (date.fromisoformat(irregular[i]["date"]) + timedelta(days=30)).isoformat()
    before = deepcopy(irregular)
    regular_result = engine.backtest(rows, engine.RunConfig())
    irregular_result = engine.backtest(irregular, engine.RunConfig())
    assert irregular_result["metrics"] == regular_result["metrics"]
    assert [s["equity"] for s in irregular_result["series"]] == [s["equity"] for s in regular_result["series"]]
    assert [s["date"] for s in irregular_result["series"]] == [r["date"] for r in irregular]
    assert irregular == before  # No sorting, interpolation or mutation.


@pytest.mark.parametrize("csv_content", ["", "date,close\n", "date,close\n2024-01-01,100\n"])
def test_empty_and_insufficient_import_history(csv_content):
    with pytest.raises(ValueError):
        parse_csv(csv_content)


@pytest.mark.parametrize("strategy", ["momentum", "mean_reversion", "ridge"])
def test_empty_direct_engine_history_is_a_validation_error(strategy):
    with pytest.raises(ValueError, match="60"):
        engine.backtest([], engine.RunConfig(strategy=strategy))


@pytest.mark.parametrize("strategy", ["momentum", "mean_reversion", "ridge"])
def test_exact_history_boundary(strategy):
    config = engine.RunConfig(strategy=strategy, lookback=40, train_window=60)
    warmup = 40 + (61 if strategy == "ridge" else 0)
    minimum = warmup + 21
    with pytest.raises(ValueError, match=f"at least {minimum}"):
        engine.backtest(demo_rows()[:minimum - 1], config)
    result = engine.backtest(demo_rows()[:minimum], config)
    assert result["metrics"]["evaluation_periods"] == 20
    assert result["metrics"]["evaluation_start"] == result["series"][warmup + 1]["date"]


@pytest.mark.parametrize("strategy", ["momentum", "mean_reversion", "ridge"])
def test_constant_prices_have_zero_risk_and_undefined_ratios(strategy):
    result = engine.backtest(price_rows([100] * 200), engine.RunConfig(strategy=strategy))
    for key in ["total_return", "cagr", "volatility", "max_drawdown", "total_cost", "fills", "benchmark_return"]:
        assert result["metrics"][key] == 0
    assert result["metrics"]["sharpe"] is None
    assert result["metrics"]["sortino"] is None
    json.dumps(result, allow_nan=False)


def test_buy_and_hold_is_exact_price_relative_and_does_not_pay_strategy_costs():
    prices = [100] * 5 + [110, 110, 90, 95] + [95] * 51
    rows = price_rows(prices)
    cheap = engine.backtest(rows, engine.RunConfig(lookback=5, fee_bps=0, slippage_bps=0))
    expensive = engine.backtest(rows, engine.RunConfig(lookback=5, fee_bps=100, slippage_bps=100))
    expected = [100_000 * price / 100 for price in prices]
    assert [r["benchmark"] for r in cheap["series"]] == expected
    assert [r["benchmark"] for r in expensive["series"]] == expected
    assert cheap["metrics"]["benchmark_return"] == pytest.approx(-.05)


def test_drawdown_against_a_hand_calculated_peak_and_trough():
    result = engine.backtest(price_rows([100] * 5 + [110, 110, 90, 95] + [95] * 51), engine.RunConfig(lookback=5, fee_bps=0, slippage_bps=0))
    assert result["series"][6]["drawdown"] == 0
    assert result["series"][7]["drawdown"] == pytest.approx(90 / 110 - 1)
    assert result["series"][8]["drawdown"] == pytest.approx(95 / 110 - 1)
    assert result["metrics"]["max_drawdown"] == pytest.approx(-2 / 11)


def test_sharpe_sortino_and_volatility_against_independent_formulas():
    values = [.02, -.01, .03, -.02]
    result = engine.return_statistics(np.array(values), 252)
    mean = statistics.mean(values)
    expected_std = statistics.stdev(values)
    downside = math.sqrt((.01 ** 2 + .02 ** 2) / 4)
    assert result["volatility"] == pytest.approx(expected_std * math.sqrt(252))
    assert result["sharpe"] == pytest.approx(mean / expected_std * math.sqrt(252))
    assert result["sortino"] == pytest.approx(mean / downside * math.sqrt(252))


@pytest.mark.parametrize("values", [[], [.01], [[.01, .02]], [.01, float("nan")], [.01, float("inf")]])
def test_invalid_risk_inputs_fail_explicitly(values):
    with pytest.raises(ValueError, match="at least two finite"):
        engine.return_statistics(np.array(values), 252)


@pytest.mark.parametrize("annualization", [0, 366])
def test_invalid_risk_annualization(annualization):
    with pytest.raises(ValueError, match="Annualization"):
        engine.return_statistics(np.array([.01, -.01]), annualization)


def test_overflowing_risk_statistics_are_rejected():
    with pytest.raises(ValueError, match="overflow"):
        engine.return_statistics(np.array([1e308, -1e308]), 252)


def test_near_zero_ratio_denominators_are_undefined_not_infinite():
    result = engine.return_statistics(np.array([1e-14, -1e-14]), 252)
    assert result["sharpe"] is None
    assert result["sortino"] is None
    assert result["volatility"] > 0


@pytest.mark.parametrize("values", [[], [[100, 101]], [100, 0], [100, -1], [100, float("nan")]])
def test_invalid_direct_signal_prices_fail_explicitly(values):
    with pytest.raises(ValueError):
        engine.signals(np.array(values), engine.RunConfig())


@pytest.mark.parametrize("values,sharpe_null,sortino_null", [([0, 0, 0], True, True), ([.01, .01, .01], True, True), ([-.01, -.01, -.01], True, False), ([.01, .02, .03], False, True), ([-.01, -.02, -.03], False, False), ([-.01, .01, 0], False, False)])
def test_sharpe_and_sortino_edge_cases(values, sharpe_null, sortino_null):
    result = engine.return_statistics(np.array(values), 252)
    assert (result["sharpe"] is None) == sharpe_null
    assert (result["sortino"] is None) == sortino_null
    if all(value < 0 for value in values):
        assert result["sortino"] < 0
    if values == [-.01, .01, 0]:
        assert result["sharpe"] == 0
        assert result["sortino"] == 0
    json.dumps(result, allow_nan=False)


def test_large_but_representable_jump_remains_finite():
    result = engine.backtest(price_rows([100] * 5 + [110, 110] + [1e10] * 53), engine.RunConfig(lookback=5))
    assert result["metrics"]["final_equity"] > 1e12
    json.dumps(result, allow_nan=False)


def test_final_signal_is_unfilled_and_last_bar_fill_pays_cost_without_forced_exit():
    only_final = engine.backtest(price_rows([100] * 59 + [110]), engine.RunConfig(lookback=5))
    assert only_final["series"][-1]["signal"] == 1
    assert only_final["series"][-1]["position"] == 0
    assert only_final["metrics"]["fills"] == 0
    last_fill = engine.backtest(price_rows([100] * 58 + [110, 110]), engine.RunConfig(lookback=5))
    assert last_fill["series"][-1]["position"] == 1
    assert last_fill["metrics"]["fills"] == 1
    assert last_fill["metrics"]["final_equity"] == pytest.approx(99_900)
    assert last_fill["metrics"]["total_cost"] == pytest.approx(100)


def test_risk_statistics_use_only_evaluation_returns():
    config = engine.RunConfig(strategy="ridge", lookback=5, train_window=30)
    result = engine.backtest(demo_rows()[:200], config)
    returns = [s["return"] for s in result["series"][37:]]
    mean = statistics.mean(returns)
    stdev = statistics.stdev(returns)
    downside = math.sqrt(sum(min(value, 0) ** 2 for value in returns) / len(returns))
    assert result["metrics"]["sharpe"] == pytest.approx(mean / stdev * math.sqrt(252))
    assert result["metrics"]["sortino"] == pytest.approx(mean / downside * math.sqrt(252))
    assert result["metrics"]["volatility"] == pytest.approx(stdev * math.sqrt(252))


def test_zero_and_nonzero_cash_cost_denominator_boundaries():
    # A one-sided position held over identical prices has zero gross risk;
    # the entry cost itself is an observed negative net return.
    prices = [100] * 5 + [110] * 55
    result = engine.backtest(price_rows(prices), engine.RunConfig(lookback=5))
    assert result["metrics"]["sharpe"] < 0
    assert result["metrics"]["sortino"] < 0
    assert result["metrics"]["volatility"] > 0


def test_legacy_saved_results_are_not_recalculated_or_required_to_have_sortino(tmp_path):
    with TestClient(create_app(tmp_path / "compatibility.db"), base_url="http://127.0.0.1") as client:
        dataset = client.post("/api/datasets/demo").json()
        store = client.app.state.store
        old_result = engine.backtest(demo_rows(), engine.RunConfig())
        old_result["engine_version"] = "1.0.0"
        old_result["metrics"].pop("sortino")
        old_result.pop("research")
        old_result.pop("portfolio")
        saved = store.add_run("Legacy shape fixture", dataset["id"], old_result)
        response = client.get(f'/api/runs/{saved["id"]}')
        assert response.json() == saved
        assert "sortino" not in response.json()["metrics"]
        assert client.get(f'/api/runs/{saved["id"]}/export').status_code == 200
        new = client.post("/api/runs", json={"dataset_id": dataset["id"]}).json()
        assert new["engine_version"] == engine.ENGINE_VERSION
        assert "sortino" in new["metrics"]


def test_cumulative_underflow_is_rejected_instead_of_flatlining_at_zero(monkeypatch):
    # A controlled legal long/cash schedule loses 99% every three bars.
    prices = ([100, 100, 1] * 400)
    schedule = np.zeros(len(prices))
    schedule[6::3] = 1
    monkeypatch.setattr(engine, "signals", lambda prices, config: schedule.copy())
    with pytest.raises(ValueError, match="underflow|exhaust capital"):
        engine.backtest(price_rows(prices), engine.RunConfig(lookback=5, fee_bps=0, slippage_bps=0))


def test_cumulative_overflow_is_rejected_without_runtime_warnings(monkeypatch):
    prices = [1, 1, 100] * 400
    schedule = np.zeros(len(prices))
    schedule[6::3] = 1
    monkeypatch.setattr(engine, "signals", lambda prices, config: schedule.copy())
    with pytest.raises(ValueError, match="overflow"):
        engine.backtest(price_rows(prices), engine.RunConfig(lookback=5, fee_bps=0, slippage_bps=0))


def test_unrepresentable_annual_growth_is_null_when_equity_is_still_finite(monkeypatch):
    prices = [1, 1, 1e10] * 20
    schedule = np.zeros(len(prices))
    schedule[6::3] = 1
    monkeypatch.setattr(engine, "signals", lambda prices, config: schedule.copy())
    result = engine.backtest(price_rows(prices), engine.RunConfig(lookback=5, fee_bps=0, slippage_bps=0))
    assert result["metrics"]["cagr"] is None
    assert math.isfinite(result["metrics"]["final_equity"])
    json.dumps(result, allow_nan=False)


def test_every_rolling_fit_uses_only_observable_labels_and_training_scaling(monkeypatch):
    prices = [r["close"] for r in demo_rows()[:110]]
    config = engine.RunConfig(strategy="ridge", lookback=5, train_window=30)
    captured = []
    original_solve = np.linalg.solve

    def record(matrix, rhs):
        captured.append((matrix.copy(), rhs.copy()))
        return original_solve(matrix, rhs)

    monkeypatch.setattr(np.linalg, "solve", record)
    engine.signals(np.array(prices), config)
    fit_times = list(range(36, len(prices), 20))
    assert len(captured) == len(fit_times)
    returns = [0] + [prices[i] / prices[i - 1] - 1 for i in range(1, len(prices))]
    for t, (matrix, rhs) in zip(fit_times, captured, strict=True):
        feature_times = list(range(t - 31, t - 1))
        assert feature_times[-1] + 2 == t
        features = [[returns[i], prices[i] / prices[i - 5] - 1, statistics.pstdev(returns[i - 4:i + 1])] for i in feature_times]
        means = [statistics.mean(column) for column in zip(*features)]
        scales = [statistics.pstdev(column) for column in zip(*features)]
        design = [[1] + [(row[j] - means[j]) / (scales[j] if scales[j] >= 1e-12 else 1) for j in range(3)] for row in features]
        labels = [returns[i + 2] for i in feature_times]
        expected_matrix = [[sum(row[i] * row[j] for row in design) + (1 if i == j and i > 0 else 0) for j in range(4)] for i in range(4)]
        expected_rhs = [sum(row[j] * label for row, label in zip(design, labels)) for j in range(4)]
        np.testing.assert_allclose(matrix, expected_matrix, rtol=1e-10, atol=1e-10)
        np.testing.assert_allclose(rhs, expected_rhs, rtol=1e-10, atol=1e-10)


@pytest.mark.parametrize("cutoff", [35, 36, 37, 55, 56, 57, 76, 100])
def test_ml_future_invariance_at_fit_and_execution_boundaries(cutoff):
    rows = demo_rows()[:200]
    changed = deepcopy(rows)
    for i in range(cutoff, len(changed)):
        changed[i]["close"] *= 1 + (i - cutoff + 1) / 100
    config = engine.RunConfig(strategy="ridge", lookback=5, train_window=30)
    original = engine.backtest(rows, config)
    mutated = engine.backtest(changed, config)
    assert original["series"][:cutoff] == mutated["series"][:cutoff]


@pytest.mark.parametrize("strategy", ["momentum", "mean_reversion", "ridge"])
def test_results_reproducible_despite_global_random_seed_changes(strategy):
    config = engine.RunConfig(strategy=strategy)
    python_state, numpy_state = random.getstate(), np.random.get_state()
    try:
        random.seed(1)
        np.random.seed(1)
        first = engine.backtest(demo_rows()[:250], config)
        random.seed(999)
        np.random.seed(999)
        second = engine.backtest(demo_rows()[:250], config)
        assert first == second
    finally:
        random.setstate(python_state)
        np.random.set_state(numpy_state)
