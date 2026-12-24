# Closing the gap to the original SignalForge goal

The original goal was a complete crypto research-to-paper-trading system with measured modeling quality. The current application completes the historical research, analytics, persistence and local API/dashboard path. It **does not yet complete** real exchange-data ingestion, forecast-quality evaluation or continuous simulated execution. The next work should connect these stages and produce evidence of correctness, rather than add more stack names.

## What exists versus the proposed product

| Original goal | Current evidence | Remaining gap |
| --- | --- | --- |
| Historical/live crypto OHLCV ingestion | Strict daily date/close CSV and synthetic fixture | Real licensed/source-attributed data, OHLCV schema, UTC closed-bar rules, ingestion checkpoints, stale-feed detection |
| Leakage-aware strategy comparison | Momentum, mean reversion, ridge regression, matched frictionless benchmark, delayed execution and causal refits | Forecast-quality metrics, additional chronological folds and a controlled final holdout |
| Statistical validity | Rolling risk, contained trade cycles, seeded block-bootstrap intervals, explicit selection caveats | Logged candidate trials; no PBO/multiple-testing correction or certified untouched holdout |
| Portfolio/risk | Historical fractional cash/share/P&L book, volatility sizing, cap/warning indicators | Persistent event-driven order lifecycle and pre-trade rejection rules |
| Paper-trading service | None; historical simulation only | Restart-safe worker, orders/fills/events/checkpoints, replay/live parity and monitoring |
| Recruiter-facing system | Local API/dashboard, exports, immutable experiments, CI/Docker configuration and generated evidence | Real screenshots/video, remote CI run, measured latency/recovery and an appropriately secured deployment |

The present results use SYNTH, not two years of BTC/USDT. Ridge predicts execution-aligned returns, not calibrated class probabilities. Buy-and-hold is the comparison benchmark, not a fourth fitted model. Neither React nor PostgreSQL is currently implemented, and neither should appear in a description of this version.

## Recommended next increments

### 1. Real data and measured predictive quality

**Deliverable:** a reproducible, frozen daily BTC/USDT CSV benchmark with provenance, alongside a model-quality report. Start with an existing local CSV; a network downloader is optional and must not introduce credential dependence. Record venue/source/license, symbol, UTC bar convention, retrieval timestamp, requested coverage, raw-file hash, normalized-data hash, missing/duplicate intervals and price/volume validation results. This is a bounded historical dataset, not an unverifiable claim of live ingestion.

Freeze the target, strategy parameters, candidate list and final dates before viewing final-test results. For the current delayed fill, retain `target[i] = return[i+2]`. Log each forecast with decision time, newest training feature/label time, model version and actual outcome. Report MAE, MSE and relative MSE versus training-only zero-return and rolling-mean predictors; add direction accuracy against the training-window majority-direction baseline. These measure prediction quality separately from net trading returns.

Use several chronological walk-forward folds, fitting scaling/model parameters only inside each training portion. Check label availability explicitly at every boundary; an arbitrary fixed gap does not prove safety for every target definition. Scikit-learn's [TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) supports ordered splits and an explicit row gap; its comparable-duration assumption also requires attention to equally spaced observations. The existing bespoke ridge alignment should remain until a replacement demonstrates identical valid timing.

If a probability classifier is added later, start with logistic regression and a training-class-prior dummy baseline before tree boosting. Evaluate log loss, Brier score, calibration and appropriate class/threshold metrics on held-out predictions. Trading net return after costs remains a separate outcome. See the [dummy baseline](https://scikit-learn.org/stable/modules/generated/sklearn.dummy.DummyClassifier.html) and [scoring documentation](https://scikit-learn.org/stable/modules/model_evaluation.html). A negative result with correct temporal evaluation is acceptable.

**Acceptance:** no future label in any fit; perturbing future prices leaves earlier forecasts unchanged; deterministic same-environment repeats; all folds/baselines/trials visible; one untouched final reporting pass; actual forecast and after-cost tables, including failures. Do not compute PBO from three selected Sharpe ratios or relabel ordinary bootstrap bounds as PBO.

### 2. Persistent replay-based paper execution

**Deliverable:** saved research configuration -> bar-event replay -> simulated order -> risk decision -> fill -> portfolio update -> dashboard. Build replay before a network feed so execution can be tested quickly and without keys.

Extend SQLite with indexed tables for paper sessions, bar events, orders, fills, ledger entries and worker checkpoints. Keep existing research tables unchanged through a tested additive migration. Assign stable event/order IDs, unique constraints and monotonic event sequence numbers; commit fill, ledger and checkpoint changes atomically. Replaying a duplicate event must not duplicate an order/fill. Avoid claiming universal exactly-once delivery; demonstrate idempotent state transitions under at-least-once replay.

Freeze session configuration and input chronology. Reuse the engine's decision/execution semantics through a shared tested component when extracting it is justified; do not maintain subtly different strategy implementations. First prove that bar-by-bar replay reproduces the batch backtest's positions, costs and P&L within documented tolerances. Represent explicit order states/rejection reasons. Add pre-trade insufficient-cash, maximum exposure, stale-price and paused-session rules; distinguish them from the current informational historical warnings.

**Acceptance:** replay parity, duplicate/reordered event handling, restart at every transaction boundary, crash/recovery without a doubled fill, P&L reconciliation, risk rejection reasons, deterministic audit trail and start/pause/resume controls. Save the commands and measured outcomes. No real-money exchange-order endpoints.

### 3. Closed-bar feed and operational monitoring

**Deliverable:** one configurable worker polls or subscribes to finalized bars through an adapter; the same event handler used in replay processes them. Add source timestamps, ingestion lag, last successful update, stale-feed state, reconnect/backoff, gaps and checkpoint recovery. Polling finalized daily bars can be a credible first version; do not label a scheduled daily update low-latency trading.

Historical crypto uses seven-day calendars: set daily annualization explicitly and validate missing expected bars. Intraday support requires a properly generalized bar-frequency/annualization contract; the current annualization upper bound is 365. OHLCV needs causal OHLC/volume validation, not a silent reinterpretation of the current close-only importer. Candle volume does not provide true bid/ask order-flow imbalance; that needs suitable trade/quote data. A closing-only simulation cannot validate intrabar stop-loss fills.

**Acceptance:** no use of unfinished candles, no order on stale/duplicate data, reconnection/restart replay without doubled fills, visible feed status and a documented outage exercise. Avoid API keys until a chosen source genuinely requires them. Keep all execution simulated.

### 4. Measured engineering quality and presentation

**Deliverable:** one end-to-end demo and a real measurements table: dataset rows, forecast-fold sample counts, job wall time, peak memory, API latency for a named workload, restart recovery time and tested event/ingestion lag. Record hardware, dependency versions, warm/cold state, repeats and distribution summaries. Do not turn unit-test count or one fast request into a throughput SLA.

Run CI remotely, build/test Docker on a Docker-equipped machine, complete browser/mobile/keyboard verification and record a 90-second demo. Keep the local deployment unless a secure shared demo is needed. A public multi-user service needs authentication/authorization, isolated jobs, retention and per-user quotas; browser origin checks alone are insufficient. Public read-only generated results plus a local interactive demo may meet portfolio needs with a smaller operational burden.

React, PostgreSQL, Redis, XGBoost, Kafka and Kubernetes are not acceptance criteria. Add a technology when measured workload, reliability or product requirements make it useful. A working SQLite event ledger with recovery tests tells a stronger engineering story than an unfinished migration.

## How this supports the resume goal

The strongest current claim is an integrated, tested research system with honest synthetic evidence and explicit temporal/accounting conventions. The strongest next claim would add **measured real-data forecast quality and restart-safe simulated execution**. Once delivered, that connects modeling to an operational decision loop and answers the original criticism that the projects are separate demos.

Do not claim deployment, real users, crypto-market performance, calibrated classifiers, feature importance, live monitoring or paper order execution until each has an artifact and an acceptance test. Your pasted earlier profile/account assessment is not verified by this repository review; no GitHub identity or repository ownership was inferred from it.
