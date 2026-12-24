"""Numerical position/cash/P&L fixtures and causal risk-rule checks."""

import json
from copy import deepcopy
from datetime import date, timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from signalforge.app import create_app
from signalforge.data import demo_rows
from signalforge.engine import RunConfig, backtest
from signalforge.portfolio import build_portfolio, simulate_sized, sizing_targets
from signalforge.research import trade_ledger


def basic_series(records):
    return [{"date": (date(2024, 1, 1) + timedelta(days=i)).isoformat(), **{key: r[key] for key in ("equity", "position", "return", "transaction_cost")}} for i, r in enumerate(records)]


def test_half_position_cash_and_shares_with_drift_rebalancing():
    prices = np.array([100., 100., 110., 110., 100., 100.])
    signals = np.array([1., 1., 1., 0., 0., 0.])
    config = RunConfig(initial_capital=1000, position_size=.5, fee_bps=0, slippage_bps=0)
    records = simulate_sized(prices, signals, config)
    assert records[0]["position"] == 0
    assert records[1]["cash"] == 500
    assert records[1]["shares"] == 5
    assert records[2]["equity"] == 1050
    assert records[2]["market_value"] == 525
    assert records[2]["cash"] == 525
    assert records[2]["shares"] == pytest.approx(525 / 110)
    assert records[2]["turnover"] == pytest.approx(25 / 1050)
    assert records[2]["filled"]
    assert not records[3]["filled"]
    assert records[4]["cash"] == pytest.approx(1002.2727272727)
    book = build_portfolio(prices, signals, basic_series(records), config, sized_records=records)
    assert book["snapshot"]["realized_pnl"] == pytest.approx(2.2727272727)
    assert book["snapshot"]["unrealized_pnl"] == 0
    cycles = trade_ledger(basic_series(records), 1000)
    assert len(cycles) == 1
    assert cycles[0]["status"] == "closed"
    assert cycles[0]["pnl"] == pytest.approx(2.2727272727)


@pytest.mark.parametrize("fee,slippage", [(100, 0), (0, 100), (50, 50)])
def test_fractional_entry_and_exit_costs_and_average_cost_pnl(fee, slippage):
    prices = np.full(6, 100.)
    signals = np.array([1., 0., 0., 0., 0., 0.])
    config = RunConfig(initial_capital=1000, position_size=.5, fee_bps=fee, slippage_bps=slippage)
    records = simulate_sized(prices, signals, config)
    assert records[1]["transaction_cost"] == 5
    assert records[1]["equity"] == 995
    assert records[1]["market_value"] == 497.5
    assert records[1]["cash"] == 497.5
    assert records[2]["transaction_cost"] == pytest.approx(4.975)
    assert records[2]["cash"] == pytest.approx(990.025)
    book = build_portfolio(prices, signals, basic_series(records), config, sized_records=records)
    assert book["series"][1]["cost_basis"] == pytest.approx(502.5)
    assert book["series"][1]["unrealized_pnl"] == pytest.approx(-5)
    assert book["series"][1]["realized_pnl"] == 0
    assert book["snapshot"]["realized_pnl"] == pytest.approx(-9.975)
    assert book["snapshot"]["unrealized_pnl"] == 0


@pytest.mark.parametrize("strategy", ["momentum", "mean_reversion", "ridge"])
@pytest.mark.parametrize("settings", [{}, {"position_size": .5, "max_position_size": .4}, {"volatility_target": .08, "max_position_size": .6}])
def test_cash_share_and_pnl_conservation_for_every_strategy(strategy, settings):
    rows = demo_rows()[:300]
    config = RunConfig(strategy=strategy, bootstrap_samples=100, **settings)
    result = backtest(rows, config)
    portfolio = result["portfolio"]
    assert portfolio["mode"] == "long_only_unlevered"
    for price_row, row, source in zip(rows, portfolio["series"], result["series"], strict=True):
        assert row["cash"] >= -1e-9
        assert row["shares"] >= 0
        assert 0 <= row["exposure"] <= config.max_position_size + 1e-12
        assert row["cash"] + row["market_value"] == pytest.approx(row["equity"])
        assert row["shares"] * price_row["close"] == pytest.approx(row["market_value"])
        assert row["realized_pnl"] + row["unrealized_pnl"] == pytest.approx(row["equity"] - config.initial_capital, abs=1e-7)
        assert row["equity"] == source["equity"]
        assert row["gross_leverage"] == row["exposure"]
    assert result["research"]["metrics"]["turnover"] == pytest.approx(sum(r["turnover"] for r in portfolio["series"][next(i for i, r in enumerate(result["series"]) if r["date"] == result["metrics"]["evaluation_start"]):]))
    json.dumps(result, allow_nan=False)


def test_maximum_position_size_is_a_hard_closing_cap_and_gap_warning_is_visible():
    prices = np.array([100., 100., 150., 150.])
    signals = np.ones(len(prices))
    config = RunConfig(max_position_size=.25, fee_bps=0, slippage_bps=0)
    records = simulate_sized(prices, signals, config)
    assert records[1]["position"] == .25
    assert records[2]["pre_trade_exposure"] > .25
    assert records[2]["position"] == .25
    book = build_portfolio(prices, signals, basic_series(records), config, sized_records=records)
    assert "pre_trade_position_limit" in book["series"][2]["alerts"]


def test_volatility_target_uses_only_returns_known_at_decision_close():
    prices = np.array([100., 101., 99., 102., 98., 103., 97., 150.])
    config = RunConfig(volatility_target=.05, volatility_lookback=5, max_position_size=.8)
    weights, estimates = sizing_targets(prices, np.ones(len(prices)), config)
    assert np.all(weights[:5] == 0)
    returns = prices[1:6] / prices[:5] - 1
    expected_volatility = returns.std(ddof=1) * np.sqrt(252)
    assert estimates[5] == pytest.approx(expected_volatility)
    assert weights[5] == pytest.approx(.05 / expected_volatility)
    records = simulate_sized(prices, np.ones(len(prices)), config)
    assert records[6]["position"] == pytest.approx(weights[5])
    assert records[7]["position"] == pytest.approx(weights[6])
    changed = prices.copy()
    changed[7] *= 2
    other, _ = sizing_targets(changed, np.ones(len(prices)), config)
    np.testing.assert_array_equal(weights[:7], other[:7])


def test_flat_volatility_caps_allocation_without_leverage():
    config = RunConfig(volatility_target=.1, volatility_lookback=5, max_position_size=.4)
    weights, _ = sizing_targets(np.full(10, 100.), np.ones(10), config)
    assert np.all(weights[:5] == 0)
    assert np.all(weights[5:] == .4)


def test_zero_position_size_keeps_all_capital_in_cash():
    result = backtest(demo_rows()[:200], RunConfig(position_size=0))
    assert result["metrics"]["fills"] == 0
    assert result["metrics"]["total_cost"] == 0
    assert result["portfolio"]["snapshot"]["cash"] == 100_000
    assert result["portfolio"]["snapshot"]["exposure"] == 0
    assert result["portfolio"]["snapshot"]["risk_status"] == "ok"


def test_drawdown_daily_loss_and_concentration_rules_are_monitoring_only():
    prices = np.array([100., 100., 80., 100., 100.])
    signals = np.ones(len(prices))
    config = RunConfig(fee_bps=0, slippage_bps=0, drawdown_warning=.2, daily_loss_warning=.2, concentration_warning=.5)
    records = simulate_sized(prices, signals, config)
    book = build_portfolio(prices, signals, basic_series(records), config, sized_records=records)
    assert set(book["series"][2]["alerts"]) >= {"drawdown", "daily_loss", "concentration"}
    assert book["series"][2]["exposure"] == 1  # No hidden stop/forced liquidation.
    assert "drawdown" not in book["series"][3]["alerts"]
    assert "daily_loss" not in book["series"][3]["alerts"]
    assert book["historical_risk_status"] == "warning"
    no_concentration = RunConfig(fee_bps=0, slippage_bps=0, concentration_warning=1)
    other = build_portfolio(prices, signals, basic_series(records), no_concentration, sized_records=records)
    assert "concentration" not in other["series"][1]["alerts"]


def test_current_and_historical_risk_status_are_separate():
    prices = np.array([100., 100., 80., 100., 100.])
    signals = np.ones(len(prices))
    config = RunConfig(fee_bps=0, slippage_bps=0, concentration_warning=1)
    records = simulate_sized(prices, signals, config)
    book = build_portfolio(prices, signals, basic_series(records), config, sized_records=records)
    assert book["historical_risk_status"] == "warning"
    assert book["snapshot"]["risk_status"] == "ok"


def test_changing_monitoring_thresholds_does_not_change_trades_or_equity():
    rows = demo_rows()[:200]
    strict = backtest(rows, RunConfig(drawdown_warning=.001, daily_loss_warning=.001, concentration_warning=.1))
    loose = backtest(rows, RunConfig(drawdown_warning=1, daily_loss_warning=1, concentration_warning=1))
    assert strict["series"] == loose["series"]
    assert strict["portfolio"]["warning_bars"] > loose["portfolio"]["warning_bars"]


def test_latest_volatility_jump_can_exceed_target_without_future_execution():
    prices = np.array([100., 100., 100., 100., 100., 100., 150., 150.])
    config = RunConfig(volatility_target=.05, volatility_lookback=5)
    records = simulate_sized(prices, np.ones(len(prices)), config)
    book = build_portfolio(prices, np.ones(len(prices)), basic_series(records), config, sized_records=records)
    assert records[6]["position"] == 1  # Flat trailing history at decision t=5.
    assert "volatility_target" in book["series"][6]["alerts"]
    assert records[7]["position"] < 1  # Respond only at the next close.


@pytest.mark.parametrize("settings", [{"position_size": -1}, {"position_size": 1.1}, {"max_position_size": 0}, {"max_position_size": 2}, {"volatility_target": 0}, {"volatility_target": float("nan")}, {"volatility_lookback": 4}, {"drawdown_warning": 0}, {"daily_loss_warning": -1}, {"concentration_warning": 1.1}, {"leverage": 2}])
def test_invalid_risk_settings_and_unsupported_leverage_are_rejected(settings):
    with pytest.raises(ValidationError):
        RunConfig(**settings)


def test_future_changes_cannot_alter_prior_sized_portfolio_or_risk_events():
    rows = demo_rows()[:300]
    changed = deepcopy(rows)
    for i in range(220, 300): changed[i]["close"] *= 1.7
    config = RunConfig(position_size=.7, max_position_size=.6, volatility_target=.1, strategy="ridge")
    first, second = [backtest(data, config) for data in (rows, changed)]
    assert first["series"][:220] == second["series"][:220]
    assert first["portfolio"]["series"][:220] == second["portfolio"]["series"][:220]


def test_sized_backtest_api_report_persistence_and_csv(tmp_path):
    path = tmp_path / "portfolio.db"
    with TestClient(create_app(path), base_url="http://127.0.0.1") as client:
        dataset = client.post("/api/datasets/demo").json()
        response = client.post("/api/runs", json={"dataset_id": dataset["id"], "config": {"position_size": .5, "max_position_size": .4, "volatility_target": .1}})
        assert response.status_code == 201, response.text
        saved = response.json()
        assert saved["portfolio"]["sizing_enabled"]
        assert client.get(f'/api/runs/{saved["id"]}/report').json() == saved
        assert client.get(f'/api/runs/{saved["id"]}/export').status_code == 200
        assert client.post("/api/runs", json={"dataset_id": dataset["id"], "config": {"position_size": 2}}).status_code == 422
    with TestClient(create_app(path), base_url="http://127.0.0.1") as client:
        assert client.get(f'/api/runs/{saved["id"]}').json() == saved


def test_volatility_warmup_and_comparison_dates_include_risk_history(tmp_path):
    with TestClient(create_app(tmp_path / "compare-risk.db"), base_url="http://127.0.0.1") as client:
        dataset = client.post("/api/datasets/demo").json()
        response = client.post("/api/comparisons", json={"dataset_id": dataset["id"], "config": {"volatility_target": .1, "volatility_lookback": 200}})
        assert response.status_code == 201, response.text
        group = response.json()
        assert len({r["metrics"]["start"] for r in group["rows"]}) == 1
        assert group["evaluation_start"] == demo_rows()[201]["date"]
