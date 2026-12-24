"""Daily long/cash simulation with explicitly lagged close signals."""

from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .errors import ResearchInputError

from .data import validate_rows

ENGINE_VERSION = "3.0.0"


class RunConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    strategy: Literal["momentum", "mean_reversion", "ridge"] = "momentum"
    lookback: int = Field(20, ge=5, le=252)
    threshold: float = Field(0.0, ge=0, le=0.25)
    fee_bps: float = Field(5, ge=0, le=100)
    slippage_bps: float = Field(5, ge=0, le=100)
    initial_capital: float = Field(100_000, ge=100, le=1e12)
    train_window: int = Field(126, ge=30, le=1260)
    ridge_alpha: float = Field(1.0, ge=0.001, le=1000)
    annualization: int = Field(252, ge=1, le=365)
    symbol: str = Field("UNSPECIFIED", min_length=1, max_length=24, pattern=r"^[A-Za-z0-9.^=_/-]+$")
    evaluation_mode: Literal["chronological", "in_sample"] = "chronological"
    train_fraction: float = Field(0.6, ge=0.2, le=0.8)
    validation_fraction: float = Field(0.2, ge=0.1, le=0.4)
    random_seed: int = Field(42, ge=0, le=4_294_967_295)
    rolling_window: int = Field(63, ge=5, le=252)
    bootstrap_samples: int = Field(200, ge=100, le=2000)
    bootstrap_block: int = Field(10, ge=1, le=63)
    position_size: float = Field(1.0, ge=0, le=1)
    max_position_size: float = Field(1.0, gt=0, le=1)
    volatility_target: float | None = Field(None, gt=0, le=1)
    volatility_lookback: int = Field(20, ge=5, le=252)
    drawdown_warning: float = Field(0.2, gt=0, le=1)
    daily_loss_warning: float = Field(0.03, gt=0, le=1)
    concentration_warning: float = Field(0.5, gt=0, le=1)

    @model_validator(mode="after")
    def check_window(self):
        if self.train_window < self.lookback and self.strategy == "ridge":
            raise ResearchInputError("ML training window must be at least the lookback.")
        if self.train_fraction + self.validation_fraction > 0.9 + 1e-12:
            raise ResearchInputError("Reserve at least 10% of evaluation bars for the final test segment.")
        return self


def signals(prices: np.ndarray, config: RunConfig) -> np.ndarray:
    """Signal at t uses only data available through close t."""
    prices = np.asarray(prices, dtype=float)
    if prices.ndim != 1 or prices.size == 0 or not np.all(np.isfinite(prices)):
        raise ResearchInputError("Signals require a nonempty, one-dimensional finite price series.")
    if np.any(prices < 1e-8) or np.any(prices > 1e12):
        raise ResearchInputError("Signal prices must be between 1e-8 and 1e12.")
    n, window = len(prices), config.lookback
    out = np.zeros(n)
    returns = np.zeros(n)
    returns[1:] = prices[1:] / prices[:-1] - 1
    if config.strategy != "ridge":
        for t in range(window, n):
            change = prices[t] / prices[t - window] - 1
            out[t] = float(change > config.threshold) if config.strategy == "momentum" else float(change < -config.threshold)
        return out
    features = np.zeros((n, 3))
    for t in range(window, n):
        features[t] = [returns[t], prices[t] / prices[t - window] - 1, np.std(returns[t - window + 1:t + 1])]
    coef = mean = scale = None
    start = window + config.train_window + 1
    for t in range(start, n):
        if (t - start) % 20 == 0:
            # A close-t signal fills at t+1 and earns return t+2.
            # Last training feature is t-2, whose target return t is known.
            x = features[t - config.train_window - 1:t - 1]
            y = returns[t - config.train_window + 1:t + 1]
            mean, scale = x.mean(axis=0), x.std(axis=0)
            scale = np.where(scale < 1e-12, 1, scale)
            design = np.column_stack([np.ones(len(x)), (x - mean) / scale])
            penalty = np.diag([0.0, config.ridge_alpha, config.ridge_alpha, config.ridge_alpha])
            coef = np.linalg.solve(design.T @ design + penalty, design.T @ y)
        prediction = np.r_[1, (features[t] - mean) / scale] @ coef
        out[t] = float(prediction > config.threshold)
    return out


def return_statistics(returns: np.ndarray, annualization: int) -> dict:
    """Zero-cash-rate ratios; Sortino uses full-sample lower partial moment.

    Downside deviation is sqrt(mean(min(return, 0)**2)), with all evaluation
    bars in the denominator. A denominator <= 1e-12 yields an undefined ratio.
    """
    values = np.asarray(returns, dtype=float)
    if values.ndim != 1 or values.size < 2 or not np.all(np.isfinite(values)):
        raise ResearchInputError("Risk statistics require at least two finite bar returns.")
    if not 1 <= annualization <= 365:
        raise ResearchInputError("Annualization must be between 1 and 365 bars per year.")
    with np.errstate(over="ignore", invalid="ignore"):
        std = float(values.std(ddof=1))
        downside = float(np.sqrt(np.mean(np.minimum(values, 0) ** 2)))
        mean = float(values.mean())
        annual_scale = float(np.sqrt(annualization))
        result = {
            "sharpe": mean / std * annual_scale if std > 1e-12 else None,
            "sortino": mean / downside * annual_scale if downside > 1e-12 else None,
            "volatility": std * annual_scale,
        }
    if not all(np.isfinite(value) for value in (std, downside, mean)) or not all(
        value is None or np.isfinite(value) for value in result.values()
    ):
        raise ResearchInputError("Risk statistics create numeric overflow; check return magnitudes.")
    return result


def warmup_bars(config: RunConfig) -> int:
    strategy_warmup = config.lookback + (config.train_window + 1 if config.strategy == "ridge" else 0)
    return max(strategy_warmup, config.volatility_lookback) if config.volatility_target is not None else strategy_warmup


def backtest(rows: list[dict], config: RunConfig, *, evaluation_start_index: int | None = None) -> dict:
    # The Python API has the same data contract as CSV ingestion. Validation
    # returns clean copies, preserving the caller's data and date order.
    rows = validate_rows(rows)
    prices = np.array([row["close"] for row in rows], dtype=float)
    warmup = warmup_bars(config)
    if len(prices) < warmup + 21:
        raise ResearchInputError(f"This configuration needs at least {warmup + 21} rows.")
    begin = warmup + 1 if evaluation_start_index is None else evaluation_start_index
    if isinstance(begin, bool) or not isinstance(begin, int) or not warmup + 1 <= begin <= len(prices) - 20:
        raise ResearchInputError("Evaluation start must follow warmup and leave at least 20 bars.")
    target = signals(prices, config)
    # Target decided at close t-1 is filled at close t. It earns return t+1.
    position = np.r_[0.0, target[:-1]]
    held = np.r_[0.0, position[:-1]]
    turnover = np.abs(position - held)
    gross = np.r_[0.0, prices[1:] / prices[:-1] - 1]
    costs = turnover * (config.fee_bps + config.slippage_bps) / 10_000
    # Fills occur at the closing mark, so costs apply after the day's return.
    net = (1 + held * gross) * (1 - costs) - 1
    sized_records = None
    if config.position_size != 1 or config.max_position_size != 1 or config.volatility_target is not None:
        from .portfolio import simulate_sized

        sized_records = simulate_sized(prices, target, config)
        position = np.array([row["position"] for row in sized_records])
        held = np.r_[0.0, position[:-1]]
        turnover = np.array([row["turnover"] for row in sized_records])
        net = np.array([row["return"] for row in sized_records])
    if np.any(net <= -1):
        raise ResearchInputError("Price changes and execution costs exhaust capital; check data quality.")
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        compounded = np.cumprod(1 + net)
        equity = config.initial_capital * compounded
        benchmark = config.initial_capital * prices / prices[0]
    if not np.all(np.isfinite(equity)) or not np.all(np.isfinite(benchmark)):
        raise ResearchInputError("Price series creates numeric overflow; check data quality.")
    if np.any(compounded < np.finfo(float).tiny):
        raise ResearchInputError("Cumulative returns create numeric underflow and exhaust capital; check data quality.")
    if sized_records is not None:
        equity = np.array([row["equity"] for row in sized_records])
    peak = np.maximum.accumulate(equity)
    drawdown = equity / peak - 1
    previous_equity = np.r_[config.initial_capital, equity[:-1]]
    with np.errstate(over="ignore", invalid="ignore"):
        if sized_records is None:
            cost_dollars = previous_equity * (1 + held * gross) * costs
        else:
            cost_dollars = np.array([row["transaction_cost"] for row in sized_records])
        total_cost = float(cost_dollars.sum())
    if not np.all(np.isfinite(cost_dollars)) or not np.isfinite(total_cost):
        raise ResearchInputError("Transaction costs create numeric overflow; check data quality.")
    evaluated = net[begin:]
    risk = return_statistics(evaluated, config.annualization)
    periods = len(evaluated)
    start_equity = float(equity[begin - 1])
    annual_log = (np.log(equity[-1]) - np.log(start_equity)) * config.annualization / periods
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        annual_growth = float(np.expm1(annual_log))
    cagr = annual_growth if np.isfinite(annual_growth) else None
    result = {
        "engine_version": ENGINE_VERSION,
        "config": config.model_dump(),
        "metrics": {
            "total_return": float(equity[-1] / config.initial_capital - 1),
            "benchmark_return": float(benchmark[-1] / config.initial_capital - 1),
            "cagr": cagr,
            **risk,
            "max_drawdown": float(drawdown.min()),
            "exposure": float(held[begin:].mean()),
            "fills": int(np.count_nonzero(turnover)),
            "total_cost": total_cost,
            "final_equity": float(equity[-1]),
            "evaluation_start": rows[begin]["date"],
            "evaluation_periods": periods,
        },
        "series": [
            {"date": row["date"], "equity": float(equity[i]), "benchmark": float(benchmark[i]),
             "drawdown": float(drawdown[i]), "signal": float(target[i]), "position": float(position[i]),
             "return": float(net[i]), "transaction_cost": float(cost_dollars[i])}
            for i, row in enumerate(rows)
        ],
        "warnings": [
            "Research simulation: adjusted daily closes required; no live orders.",
            "Signals fill at the following close; positions earn returns from the next interval.",
            "Cash earns zero. Open positions are marked to market without forced liquidation.",
            "Sharpe, Sortino, volatility, exposure and CAGR exclude warmup; other metrics cover the full series.",
            "Dates are observation labels; no missing-session filling or exchange-calendar validation is performed.",
            "Historical results and repeated strategy selection do not establish future performance.",
        ],
    }
    from .research import build_research
    from .portfolio import build_portfolio

    result["portfolio"] = build_portfolio(prices, target, result["series"], config, sized_records=sized_records)
    result["research"] = build_research(rows, result, config, begin)
    return result
