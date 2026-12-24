"""Post-simulation analytics. None of these calculations influence signals."""

import math
import platform

import numpy as np

from .errors import ResearchInputError

from .data import fingerprint
from .engine import ENGINE_VERSION, RunConfig, return_statistics

STRATEGY_NAMES = {"momentum": "Trend momentum", "mean_reversion": "Mean reversion", "ridge": "Walk-forward ridge"}


def finite_growth(log_growth: float) -> float | None:
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        value = float(np.expm1(log_growth))
    return value if math.isfinite(value) else None


def drawdowns(returns: np.ndarray) -> tuple[np.ndarray, list[int]]:
    log_wealth = np.r_[0.0, np.cumsum(np.log1p(returns))]
    dips = np.expm1(log_wealth[1:] - np.maximum.accumulate(log_wealth)[1:])
    durations, duration = [], 0
    for dip in dips:
        duration = duration + 1 if dip < -1e-12 else 0
        durations.append(duration)
    return dips, durations


def trade_ledger(series: list[dict], initial_capital: float) -> list[dict]:
    """Each complete long/cash round trip includes both entry and exit costs."""
    trades, active = [], None
    for i, row in enumerate(series):
        previous_position = series[i - 1]["position"] if i else 0
        if row["position"] > 0 and previous_position == 0:
            active = {"entry_index": i, "entry_date": row["date"],
                      "entry_equity": series[i - 1]["equity"] if i else initial_capital,
                      "entry_cost": row["transaction_cost"]}
        elif row["position"] == 0 and previous_position > 0 and active is not None:
            trades.append(active | {"exit_index": i, "exit_date": row["date"], "status": "closed",
                                    "pnl": row["equity"] - active["entry_equity"],
                                    "return": row["equity"] / active["entry_equity"] - 1,
                                    "exit_cost": row["transaction_cost"]})
            active = None
    if active is not None:
        trades.append(active | {"exit_index": None, "exit_date": None, "status": "open",
                                "pnl": series[-1]["equity"] - active["entry_equity"],
                                "return": series[-1]["equity"] / active["entry_equity"] - 1,
                                "exit_cost": None})
    return trades


def period_metrics(series: list[dict], trades: list[dict], config: RunConfig, begin: int, end: int, portfolio=None) -> dict:
    selected = series[begin:end]
    values = np.array([s["return"] for s in selected])
    benchmark_logs = np.array([math.log(series[i]["benchmark"]) - math.log(series[i - 1]["benchmark"]) for i in range(begin, end)])
    dips, durations = drawdowns(values)
    annualized = finite_growth(float(np.log1p(values).sum()) * config.annualization / len(values))
    closed = [t for t in trades if t["status"] == "closed" and t["entry_index"] >= begin and t["exit_index"] < end]
    wins = [t["pnl"] for t in closed if t["pnl"] > 0]
    loss = -sum(t["pnl"] for t in closed if t["pnl"] < 0)
    maximum_drawdown = float(dips.min())
    turnover = sum(portfolio[i]["turnover"] if portfolio is not None else abs(series[i]["position"] - series[i - 1]["position"]) for i in range(begin, end))
    profit_factor = sum(wins) / loss if loss > 0 else None
    calmar = annualized / abs(maximum_drawdown) if annualized is not None and maximum_drawdown < -1e-12 else None
    return {
        "total_return": finite_growth(float(np.log1p(values).sum())),
        "annualized_return": annualized, **return_statistics(values, config.annualization),
        "max_drawdown": maximum_drawdown, "calmar": calmar if calmar is None or math.isfinite(calmar) else None,
        "number_of_trades": len(closed), "win_rate": len(wins) / len(closed) if closed else None,
        "profit_factor": profit_factor if profit_factor is None or math.isfinite(profit_factor) else None,
        "turnover": float(turnover), "annualized_turnover": float(turnover * config.annualization / len(values)),
        "total_transaction_costs": float(sum(s["transaction_cost"] for s in selected)),
        "benchmark_return": finite_growth(float(benchmark_logs.sum())),
        "max_drawdown_duration": max(durations), "current_drawdown_duration": durations[-1],
        "bars": len(selected), "start": selected[0]["date"], "end": selected[-1]["date"],
    }


def bootstrap_intervals(values: np.ndarray, config: RunConfig, *, seed: int) -> dict:
    """Circular moving-block percentile intervals; batches cap temporary memory."""
    values = np.asarray(values, dtype=float)
    if values.ndim != 1 or values.size < 2 or not np.all(np.isfinite(values)) or np.any(values <= -1):
        raise ResearchInputError("Bootstrap requires at least two finite returns greater than -1.")
    n, count = len(values), config.bootstrap_samples
    block = min(config.bootstrap_block, n)
    rng = np.random.default_rng(seed)
    logs, sharpes = [], []
    for first in range(0, count, 32):
        size = min(32, count - first)
        starts = rng.integers(0, n, (size, math.ceil(n / block)))
        indices = ((starts[:, :, None] + np.arange(block)) % n).reshape(size, -1)[:, :n]
        sampled = values[indices]
        logs.extend(np.log1p(sampled).sum(axis=1).tolist())
        deviations = sampled.std(axis=1, ddof=1)
        means = sampled.mean(axis=1)
        sharpes.extend(float(mean / sd * np.sqrt(config.annualization)) for mean, sd in zip(means, deviations) if sd > 1e-12)
    log_bounds = np.quantile(logs, [.025, .975])
    sharpe_bounds = np.quantile(sharpes, [.025, .975]).tolist() if sharpes else [None, None]
    return {
        "method": "circular moving-block percentile", "confidence": .95, "samples": count,
        "block_length": block, "seed": seed,
        "total_return": {"lower": finite_growth(float(log_bounds[0])), "upper": finite_growth(float(log_bounds[1]))},
        "annualized_return": {"lower": finite_growth(float(log_bounds[0]) * config.annualization / n),
                              "upper": finite_growth(float(log_bounds[1]) * config.annualization / n)},
        "sharpe": {"lower": sharpe_bounds[0], "upper": sharpe_bounds[1], "defined_replicates": len(sharpes)},
        "limitations": "Conditional on observed returns and block length; does not account for model selection, refitting uncertainty or regime changes. Not a forecast.",
    }


def build_research(rows: list[dict], result: dict, config: RunConfig, begin: int) -> dict:
    series = result["series"]
    portfolio = result.get("portfolio", {}).get("series")
    trades = trade_ledger(series, config.initial_capital)
    metrics = period_metrics(series, trades, config, begin, len(rows), portfolio)
    n = len(rows) - begin

    def segment(start, end):
        return {"start_index": start, "end_index_exclusive": end,
                "metrics": period_metrics(series, trades, config, start, end, portfolio)}

    if config.evaluation_mode == "chronological":
        train_end = begin + int(n * config.train_fraction)
        validation_end = train_end + int(n * config.validation_fraction)
        splits = {"training": segment(begin, train_end), "validation": segment(train_end, validation_end),
                  "test": segment(validation_end, len(rows))}
        test_values = np.array([s["return"] for s in series[validation_end:]])
        out_of_sample = {"status": "chronological_prequential", "metrics": splits["test"]["metrics"],
                         "confidence_intervals": bootstrap_intervals(test_values, config, seed=config.random_seed + 1)}
    else:
        splits = {"training": segment(begin, len(rows)), "validation": None, "test": None}
        out_of_sample = {"status": "not_reserved", "metrics": None, "confidence_intervals": None}
    warnings = ["Split labels do not certify an untouched holdout. Parameters are user-selected; adaptive ML updates use only labels known at each close."]
    if metrics["number_of_trades"] < 10:
        warnings.append("Too few completed trades: fewer than 10 fully contained round trips in the evaluation period.")
    if config.evaluation_mode == "in_sample":
        warnings.append("In-sample/full-sample exploration only: no validation or final test period was reserved.")
    if metrics["total_return"] is not None and metrics["benchmark_return"] is not None and metrics["total_return"] < metrics["benchmark_return"]:
        warnings.append("Strategy underperforms frictionless buy-and-hold over the same evaluation period after strategy costs.")
    if splits["test"] and splits["test"]["metrics"]["number_of_trades"] < 10:
        warnings.append("Final test segment has fewer than 10 completed trades; out-of-sample evidence is limited.")
    if splits["test"] and splits["test"]["metrics"]["bars"] <= config.bootstrap_block:
        warnings.append("Test segment is no longer than the bootstrap block: circular return intervals can collapse and are not reliable uncertainty evidence.")
    if metrics["total_return"] is None or metrics["annualized_return"] is None:
        warnings.append("A compounded or annualized return exceeds floating-point range and is reported as null.")
    values = np.array([s["return"] for s in series[begin:]])
    dips, durations = drawdowns(values)
    rolling, monthly = [], {}
    for offset, row in enumerate(series[begin:]):
        risk = {"sharpe": None, "volatility": None}
        if offset + 1 >= config.rolling_window:
            risk = return_statistics(values[offset + 1 - config.rolling_window:offset + 1], config.annualization)
        rolling.append({"date": row["date"], "sharpe": risk["sharpe"], "volatility": risk["volatility"],
                        "drawdown": float(dips[offset]), "drawdown_duration": durations[offset]})
        key = row["date"][:7]
        bucket = monthly.setdefault(key, {"strategy_log": 0.0, "benchmark_log": 0.0, "bars": 0})
        bucket["strategy_log"] += math.log1p(row["return"])
        i = begin + offset
        bucket["benchmark_log"] += math.log(series[i]["benchmark"]) - math.log(series[i - 1]["benchmark"])
        bucket["bars"] += 1
    initial_fit = None
    if config.strategy == "ridge":
        t = config.lookback + config.train_window + 1
        initial_fit = {"feature_start": rows[config.lookback]["date"], "feature_end": rows[t - 2]["date"],
                       "label_end": rows[t]["date"], "first_prediction": rows[t]["date"], "refit_every_bars": 20}
    return {
        "dataset": {"name": "Unnamed price series", "symbol": config.symbol, "start": rows[0]["date"],
                    "end": rows[-1]["date"], "fingerprint": fingerprint(rows)},
        "strategy_name": STRATEGY_NAMES[config.strategy], "parameters": config.model_dump(),
        "random_seed": config.random_seed, "engine_version": ENGINE_VERSION,
        "environment": {"python": platform.python_version(), "numpy": np.__version__},
        "evaluation_mode": config.evaluation_mode, "metrics": metrics, "splits": splits,
        "initial_fit_period": initial_fit, "out_of_sample": out_of_sample,
        "trades": trades, "rolling_window": config.rolling_window, "rolling": rolling,
        "monthly_returns": [{"month": key, "total_return": finite_growth(bucket["strategy_log"]),
                             "benchmark_return": finite_growth(bucket["benchmark_log"]), "bars": bucket["bars"]}
                            for key, bucket in monthly.items()],
        "confidence_intervals": bootstrap_intervals(values, config, seed=config.random_seed),
        "warnings": warnings,
        "conventions": {"trade_statistics": "Closed exposure cycles from cash to long and back, fully contained in each segment. P&L includes rebalancing costs; open/boundary-crossing cycles are excluded.",
                        "period_returns": "Net marked returns with positions carried across split boundaries; no reset or artificial liquidation.",
                        "turnover": "Requested pre-cost rebalance notional divided by marked equity; includes drift rebalances. 1.0 is one portfolio-value entry or exit.",
                        "drawdown_duration": "Consecutive observed bars below the running peak by more than 1e-12; not calendar days."},
    }
