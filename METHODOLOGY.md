# SignalForge methodology

Engine version **3.0.0**. Historical daily close simulation, single asset, long/cash only. No real-money trading. This document describes implemented behavior; [ROADMAP.md](ROADMAP.md) separates planned extensions.

## Data assumptions

Import 60-10,000 strictly increasing, unique canonical ISO dates and finite closes in `[1e-8, 1e12]`. CSV column names are case-sensitive; extra declared columns are ignored after structural validation. No automatic sorting, forward filling, exchange-calendar verification, corporate-action adjustment or survivorship correction occurs. The user must supply consistently denominated, appropriately adjusted prices. Dates are observation labels, not proof of equally spaced trading sessions.

The demo is 1,000 artificial weekday prices from a private `random.Random(42)` generator, starting at 100 with lognormal shocks and three predetermined drift regimes. It is not BTC/USDT, ETH/USDT or evidence about a financial market. The current annualization default is 252; daily crypto observations would normally require the explicit 365 setting. Intraday bars require a change to the current annualization contract rather than relabeling 252 bars as a year.

## Decision and execution clock

With close `P[t]`, define `r[t] = P[t]/P[t-1] - 1`, with initial return zero.

1. Observe the final close at `t` and compute features using data through `t`.
2. Generate the long/cash decision at that close.
3. Fill that decision at close `t+1`, charging proportional fees and slippage.
4. The newly filled position first earns the interval from close `t+1` to `t+2`.

```mermaid
sequenceDiagram
    participant Data as Observed closes
    participant Model as Signal model
    participant Book as Simulated portfolio
    Data->>Model: Close t, features through t
    Model->>Book: Decision for following close
    Data->>Book: Close t+1, mark previous holdings
    Book->>Book: Execute delayed decision and charge costs
    Data->>Book: Close t+2, new holding earns interval return
```

The final observation's decision cannot fill. A final-close fill incurs costs but has no subsequent return. Positions remain marked at the end; no imaginary liquidation or exit fee is added. Cash earns zero. There is no borrowing, shorting, intraday stop, liquidity constraint or order book.

## Strategies and training labels

- Momentum: long if `P[t]/P[t-L] - 1 > threshold`.
- Mean reversion: long if that change is below `-threshold`.
- Ridge: regress the execution-aligned future return on three causal features: `r[t]`, the L-bar price change and population standard deviation of the last L one-bar returns. Long if the predicted return exceeds the threshold.

For ridge, feature row `i` targets `r[i+2]`, the return from close `i+1` to `i+2`. This is a one-bar return with a two-index offset, **not** a two-bar cumulative target. At prediction time `t`, training feature indices are `t-T-1` through `t-2` inclusive; their labels end at `t`. All labels are therefore known when training occurs. Using row `t-1` would leak `r[t+1]`.

Initial prediction is at `t=L+T+1`. Refit every 20 observed bars on the trailing T eligible feature rows. Feature means/scales are computed using that training window alone; near-zero scales become 1. A ridge linear solve uses an unpenalized intercept and configured coefficient penalty. There is no randomized fitting, probability output, learned feature selection or automatic hyperparameter tuning. The analytics seed affects bootstrap sampling; it does not change strategy decisions.

Warmup depends on the selected strategy and volatility lookback. At least 20 evaluation observations must remain. Comparisons use `max(warmup of all compared configs)+1` as the common evaluation start; earlier returns can still affect the portfolio's carried capital. The common-period report compares returns over identical observation dates, not artificially reset accounts.

## Costs, sizing and accounting

In default all/cash mode, `position[t]=signal[t-1]` is the weight after close-t execution; the return ending at t is earned by `position[t-1]`. Define `c=(fee_bps+slippage_bps)/10000`:

```text
turnover[t] = abs(position[t] - position[t-1])
marked[t]   = equity[t-1] * (1 + position[t-1] * r[t])
cost[t]     = marked[t] * turnover[t] * c
equity[t]   = marked[t] - cost[t]
```

Fees and slippage apply on entry and exit, including the closing mark's prior holding return. Ten combined bps means 0.1% per unit one-way turnover; a full entry and exit have two charges. Slippage is a portfolio haircut, not a simulated bid/ask fill.

Optional fractional sizing caps the decision weight by configured position size, maximum size and an optional volatility target divided by annualized trailing sample volatility. The estimate at decision t uses observed returns through t, then the target fills at t+1. Zero/undefined estimated volatility does not justify leverage. Daily drift rebalancing can incur costs even without changing the long/cash signal. Costs are charged on requested pre-cost rebalance notional; the post-cost risky holding is adjusted to the target weight. The JSON report records this convention.

The portfolio tracks cash, fractional shares, marked value, average-cost basis, realized/unrealized P&L, turnover and fees. Floating-point arithmetic has no tax lots, cent rounding or FX conversion. Monitoring flags include drawdown, observed-bar loss, concentration, pre-trade cap overshoot and estimated volatility overshoot. **Flags do not automatically liquidate or block orders.** Price gaps/drift may breach targets before the next close; there is no intraday protection or guaranteed realized volatility cap.

## Reporting scopes and statistics

Legacy headline `metrics` retain compatibility: total return, drawdown, costs and final equity cover full history; risk ratios/CAGR/exposure exclude warmup. For consistent comparisons use `research.metrics`, whose fields all use its recorded evaluation period, or the corresponding split's `metrics`. The generated RESULTS.md uses research-period fields exclusively.

Chronological reporting uses floor(N*train_fraction) development bars, floor(N*validation_fraction) validation bars and the remainder as final test, default 60/20/20. These are reporting boundaries, not instructions to fit on future data. Ridge continues refitting from labels known at each close, including earlier outcomes in the test period. Status `chronological_prequential` describes this adaptive evaluation. It is not a certified untouched holdout, and manual repeated selection can overfit it. `in_sample` mode reserves no test and warns explicitly.

Segment returns compound from prior-close equity, retaining boundary-crossing positions. Trade statistics count closed cash->long->cash exposure cycles wholly contained in that segment. Open/crossing cycles affect marked returns but are excluded from hit rate/profit factor. Rebalance fills are not separate closed cycles. Costs include all fills within the segment.

| Statistic | Convention |
| --- | --- |
| Net return | Product of observed net return factors minus one |
| Annualized return | Geometric growth scaled by configured bars/year and observed count, not elapsed calendar days |
| Volatility | Sample standard deviation (`ddof=1`) times sqrt(bars/year) |
| Sharpe | Mean net return / sample standard deviation times sqrt(bars/year); zero risk-free/cash rate |
| Sortino | Mean / sqrt(mean(min(return,0)^2)) times sqrt(bars/year); all bars in downside denominator |
| Maximum drawdown | Lowest wealth/running-peak minus one, including starting wealth in research-period peak |
| Calmar | Annualized return / absolute maximum drawdown |
| Win rate | Positive-P&L fully contained closed cycles / all such cycles, including breakeven |
| Profit factor | Gross positive dollar cycle P&L / absolute gross negative cycle P&L |
| Turnover | Requested pre-cost traded notional / marked equity; full entry 1.0, round trip 2.0 before rebalancing |
| Drawdown duration | Consecutive observed bars below peak by more than 1e-12; not calendar days |

Undefined or unrepresentable ratios are JSON null, not infinity or a claim of zero risk. Sharpe/Sortino denominators at most 1e-12 are undefined; no losses makes profit factor undefined. Invalid/overflowing/exhausted equity paths are rejected. Rolling risk uses trailing evaluation bars only, null until a complete window; monthly returns compound observed net returns and may have partial first/last months. Buy-and-hold is frictionless, fully invested from the first close; research-period benchmark returns use the same period boundaries as the strategy.

## Uncertainty and validity

The seeded circular moving-block bootstrap samples contiguous blocks with replacement, wraps at the period end and concatenates to the observed period length. Defaults: 200 samples, block length 10, 95% percentile bounds on compounded return, annualized return and Sharpe; maximum 2,000 replicates with batches of at most 32. Evaluation uses the configured seed and final test uses seed+1. Undefined replicate Sharpes are excluded with a defined-count field. Blocks are capped at segment length; short segments can produce degenerate intervals and warnings.

Intervals condition on observed strategy returns and block choice. They do not retrain ridge, fix selection bias, capture future regimes, estimate PBO or guarantee statistical coverage. No model-quality claim follows from high in-sample Sharpe. Warning thresholds include fewer than ten contained closed cycles, insufficient final-test cycles, exploratory-only reports and underperformance against same-period frictionless buy-and-hold after costs.

Regression tests cover delayed fills, label horizons, future-data perturbation, training-only normalization, fees, benchmarks, numeric edge cases, fixed-seed reproducibility, portfolio reconciliation and split boundaries. These test implemented assumptions; they cannot certify data quality or profitable deployment. Forecast MSE/MAE, classifier calibration and genuine market generalization remain work for the next research milestone.
