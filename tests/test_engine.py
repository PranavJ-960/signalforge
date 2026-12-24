from datetime import date, timedelta

import numpy as np
import pytest
from pydantic import ValidationError

from signalforge.data import demo_rows
from signalforge.engine import RunConfig, backtest, signals


def rows_for(prices):
    start = date(2020, 1, 1)
    return [{"date": (start + timedelta(days=i)).isoformat(), "close": float(price)} for i, price in enumerate(prices)]


def test_signal_fills_next_close_and_only_then_earns_returns():
    # At bar 5 momentum becomes positive. Buy at bar 6 (200); bar 7 earns +10%.
    prices = [100] * 5 + [110, 200, 220] + [220] * 52
    config = RunConfig(lookback=5, fee_bps=0, slippage_bps=0)
    result = backtest(rows_for(prices), config)
    series = result["series"]
    assert series[5]["position"] == 0
    assert series[6]["position"] == 1
    assert series[6]["equity"] == 100_000
    assert series[7]["equity"] == pytest.approx(110_000)
    assert result["metrics"]["total_return"] == pytest.approx(.1)


def test_exact_entry_and_exit_costs():
    prices = [100] * 5 + [110] * 55
    config = RunConfig(lookback=5, fee_bps=5, slippage_bps=5)
    result = backtest(rows_for(prices), config)
    assert result["metrics"]["fills"] == 2
    assert result["metrics"]["final_equity"] == pytest.approx(100_000 * .999 ** 2)
    assert result["metrics"]["total_cost"] == pytest.approx(100 + 99.9)


@pytest.mark.parametrize("strategy", ["momentum", "mean_reversion", "ridge"])
def test_future_prices_cannot_change_past_signals_or_equity(strategy):
    rows = demo_rows()[:400]
    config = RunConfig(strategy=strategy, lookback=10, train_window=60)
    prices = np.array([row["close"] for row in rows])
    changed = prices.copy()
    changed[250:] *= np.linspace(1.2, 2, len(changed) - 250)
    np.testing.assert_array_equal(signals(prices, config)[:250], signals(changed, config)[:250])
    before = backtest(rows, config)
    after = backtest(rows_for(changed), config)
    np.testing.assert_array_equal([s["equity"] for s in before["series"][:250]], [s["equity"] for s in after["series"][:250]])


def test_walk_forward_predictions_match_a_truncated_history():
    prices = np.array([row["close"] for row in demo_rows()[:350]])
    config = RunConfig(strategy="ridge", lookback=10, train_window=60)
    full = signals(prices, config)
    for endpoint in (71, 94, 167, 289):
        assert full[endpoint] == signals(prices[:endpoint + 1], config)[-1]


def test_ridge_forecast_horizon_matches_delayed_execution():
    # Independently construct the first rolling fit. Feature i must target i+2,
    # with the final known target at prediction time t.
    prices = 100 * np.exp(np.cumsum(.001 + .0001 * np.sin(np.arange(120))))
    lookback, train = 5, 30
    t = lookback + train + 1
    returns = np.r_[0, prices[1:] / prices[:-1] - 1]

    def features(i):
        return [returns[i], prices[i] / prices[i - lookback] - 1, np.std(returns[i - lookback + 1:i + 1])]

    indices = range(lookback, t - 1)
    x = np.array([features(i) for i in indices])
    y = np.array([returns[i + 2] for i in indices])
    mean, scale = x.mean(0), x.std(0)
    scale[scale < 1e-12] = 1
    design = np.column_stack([np.ones(train), (x - mean) / scale])
    coefficients = np.linalg.solve(design.T @ design + np.diag([0, 1, 1, 1]), design.T @ y)
    expected = np.r_[1, (np.array(features(t)) - mean) / scale] @ coefficients
    assert expected > 1e-7
    low = signals(prices, RunConfig(strategy="ridge", lookback=lookback, train_window=train, threshold=expected - 1e-7))
    high = signals(prices, RunConfig(strategy="ridge", lookback=lookback, train_window=train, threshold=expected + 1e-7))
    assert np.all(low[:t] == 0)
    assert low[t] == 1
    assert high[t] == 0


def test_exit_cost_is_charged_on_the_current_closing_mark():
    prices = [100] * 5 + [110, 110, 90, 95] + [95] * 51
    result = backtest(rows_for(prices), RunConfig(lookback=5, fee_bps=100, slippage_bps=0))
    # Buy at bar 6, decide to exit at bar 7, sell at bar 8.
    assert result["series"][6]["transaction_cost"] == pytest.approx(1000)
    assert result["series"][8]["transaction_cost"] == pytest.approx(99_000 * 95 / 110 * .01)
    assert result["series"][8]["equity"] == pytest.approx(99_000 * 95 / 110 * .99)


def test_constant_market_stays_in_cash_with_undefined_sharpe():
    result = backtest(rows_for([100] * 100), RunConfig())
    assert result["metrics"]["total_return"] == 0
    assert result["metrics"]["sharpe"] is None
    assert result["metrics"]["max_drawdown"] == 0
    assert result["metrics"]["fills"] == 0


def test_higher_costs_cannot_improve_same_signals():
    rows = demo_rows()
    cheap = backtest(rows, RunConfig(fee_bps=0, slippage_bps=0))
    expensive = backtest(rows, RunConfig(fee_bps=30, slippage_bps=30))
    assert expensive["metrics"]["final_equity"] < cheap["metrics"]["final_equity"]


def test_short_data_and_invalid_parameters_fail():
    with pytest.raises(ValueError, match="needs at least"):
        backtest(demo_rows()[:100], RunConfig(strategy="ridge"))
    for config in [{"lookback": 0}, {"fee_bps": -1}, {"threshold": float("nan")}, {"strategy": "unknown"}, {"typo": 1}, {"strategy": "ridge", "lookback": 100, "train_window": 30}]:
        with pytest.raises(ValidationError):
            RunConfig(**config)


def test_reproducible_run_and_warmup_metrics():
    rows = demo_rows()
    config = RunConfig(strategy="ridge", lookback=10, train_window=60)
    result = backtest(rows, config)
    assert result == backtest(rows, config)
    assert result["metrics"]["evaluation_start"] == rows[72]["date"]
    assert result["metrics"]["evaluation_periods"] == 928
    equity = np.array([row["equity"] for row in result["series"]])
    assert result["metrics"]["max_drawdown"] == pytest.approx(np.min(equity / np.maximum.accumulate(equity) - 1))
    assert result["metrics"]["cagr"] == pytest.approx((equity[-1] / equity[71]) ** (252 / 928) - 1)


def test_extreme_data_is_rejected_instead_of_storing_infinite_values():
    prices = [100] * 5 + [1e12] * 3 + [1e-8] + [100] * 51
    with pytest.raises(ValueError, match="exhaust capital"):
        backtest(rows_for(prices), RunConfig(lookback=5))
