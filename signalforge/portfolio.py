"""Causal closing-weight sizing, cash/share accounting and risk monitoring."""

import math

from .errors import ResearchInputError

import numpy as np


def sizing_targets(prices, signals, config):
    """Decisions at close t use returns through t and execute at close t+1."""
    weights = np.zeros(len(prices))
    estimates = [None] * len(prices)
    asset_returns = np.r_[0.0, prices[1:] / prices[:-1] - 1]
    for t in range(len(prices)):
        if t >= config.volatility_lookback:
            estimates[t] = float(np.std(asset_returns[t - config.volatility_lookback + 1:t + 1], ddof=1) * np.sqrt(config.annualization))
        weight = min(config.position_size, config.max_position_size)
        if config.volatility_target is not None:
            if estimates[t] is None:
                weight = 0.0
            elif estimates[t] > 1e-12:
                weight = min(weight, config.volatility_target / estimates[t])
        weights[t] = weight * signals[t]
    return weights, estimates


def simulate_sized(prices, signals, config):
    """Rebalance fractional shares at the following close; cash earns zero.

    Costs preserve the legacy marked-value haircut convention: charge c times
    requested pre-cost notional, then allocate post-cost equity to the target.
    This is an approximation, not a broker's exact fee-on-executed-shares rule.
    """
    weights, estimates = sizing_targets(prices, signals, config)
    cash, shares, previous_equity = float(config.initial_capital), 0.0, float(config.initial_capital)
    rate = (config.fee_bps + config.slippage_bps) / 10_000
    records = []
    for t, raw_price in enumerate(prices):
        price = float(raw_price)
        marked_asset = shares * price
        marked = cash + marked_asset
        target = float(weights[t - 1]) if t else 0.0
        requested = target * marked - marked_asset
        filled = abs(requested) > max(marked * 1e-12, 1e-12)
        cost = abs(requested) * rate if filled else 0.0
        equity = marked - cost
        if not math.isfinite(equity) or equity <= 0:
            raise ResearchInputError("Sized portfolio creates numeric overflow or exhausts capital.")
        before_exposure = marked_asset / marked
        if filled:
            market_value = target * equity
            shares, cash = market_value / price, equity - market_value
        else:
            market_value = marked_asset
        records.append({"equity": float(equity), "position": float(market_value / equity),
                        "return": float(equity / previous_equity - 1), "transaction_cost": float(cost),
                        "turnover": float(abs(requested) / marked) if filled else 0.0,
                        "filled": bool(filled), "cash": float(cash), "shares": float(shares),
                        "market_value": float(market_value), "pre_trade_exposure": float(before_exposure),
                        "target_weight": target})
        previous_equity = equity
    return records


def build_portfolio(prices, signals, series, config, *, sized_records=None):
    """Average-cost P&L and alerts; historical flags never change past orders."""
    weights, estimates = sizing_targets(prices, signals, config)
    history, events = [], []
    shares_before, basis, realized = 0.0, 0.0, 0.0
    peak = float(config.initial_capital)
    for t, row in enumerate(series):
        price = float(prices[t])
        equity, exposure = row["equity"], row["position"]
        extra = sized_records[t] if sized_records is not None else None
        market_value = extra["market_value"] if extra else equity * exposure
        cash = extra["cash"] if extra else equity - market_value
        shares = extra["shares"] if extra else market_value / price
        previous_position = series[t - 1]["position"] if t else 0
        filled = extra["filled"] if extra else exposure != previous_position
        turnover = extra["turnover"] if extra else abs(exposure - previous_position)
        cost = row["transaction_cost"]
        if filled:
            change = shares - shares_before
            if change > 0:
                basis += change * price + cost
            elif shares_before > 0:
                removed_basis = basis * min(1.0, -change / shares_before)
                realized += -change * price - cost - removed_basis
                basis -= removed_basis
        if exposure == 0:
            basis = 0.0
        unrealized = market_value - basis
        peak = max(peak, equity)
        drawdown = equity / peak - 1
        current_vol = estimates[t] * exposure if estimates[t] is not None else None
        before_exposure = extra["pre_trade_exposure"] if extra else (previous_position if t else 0.0)
        flags = []
        if drawdown <= -config.drawdown_warning + 1e-12:
            flags.append("drawdown")
        if row["return"] <= -config.daily_loss_warning + 1e-12:
            flags.append("daily_loss")
        if exposure > config.concentration_warning + 1e-12:
            flags.append("concentration")
        if before_exposure > config.max_position_size + 1e-12:
            flags.append("pre_trade_position_limit")
        if config.volatility_target is not None and current_vol is not None and current_vol > config.volatility_target * (1 + 1e-9):
            flags.append("volatility_target")
        record = {"date": row["date"], "equity": equity, "cash": float(cash), "market_value": float(market_value),
                  "shares": float(shares), "exposure": exposure, "gross_leverage": exposure,
                  "target_weight": float(weights[t - 1]) if t else 0.0,
                  "next_target_weight": float(weights[t]), "pre_trade_exposure": float(before_exposure),
                  "estimated_asset_volatility": estimates[t], "estimated_portfolio_volatility": current_vol,
                  "decision_asset_volatility": estimates[t - 1] if t else None,
                  "cost_basis": float(basis), "realized_pnl": float(realized), "unrealized_pnl": float(unrealized),
                  "total_pnl": float(equity - config.initial_capital), "transaction_cost": cost,
                  "turnover": float(turnover), "filled": bool(filled), "drawdown": float(drawdown),
                  "bar_return": row["return"], "risk_status": "warning" if flags else "ok", "alerts": flags}
        if any(isinstance(value, (int, float)) and not math.isfinite(value) for value in record.values()):
            raise ResearchInputError("Portfolio accounting creates numeric overflow; check data quality.")
        if flags:
            events.append({"date": row["date"], "codes": flags})
        history.append(record)
        shares_before = shares
    return {
        "mode": "long_only_unlevered", "sizing_enabled": sized_records is not None,
        "limits": {key: getattr(config, key) for key in ("position_size", "max_position_size", "volatility_target", "volatility_lookback", "drawdown_warning", "daily_loss_warning", "concentration_warning")},
        "snapshot": history[-1], "series": history, "events": events,
        "historical_risk_status": "warning" if events else "ok", "warning_bars": len(events),
        "conventions": [
            "Fractional shares, one asset plus non-interest-bearing cash; no borrowing, shorts or leverage.",
            "Average-cost basis capitalizes buy costs; sell costs reduce realized proceeds. Open holdings are marked without an assumed exit.",
            "Sizing decisions use only the prior close at execution. Volatility estimates are trailing sample deviations annualized by observed bars.",
            "Maximum position size constrains closing rebalance weights; price gaps can breach it before the next close. Volatility targets are estimates, not guarantees.",
            "Drawdown, daily-loss and concentration alerts monitor conditions only; they do not force liquidation or prevent losses.",
            "Requested pre-cost notional determines cost haircuts; actual post-cost share notional differs slightly. This preserves the historical cost convention.",
        ],
    }
