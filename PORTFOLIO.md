# Presenting SignalForge

## Concise project description

SignalForge is a local quantitative research platform built with Python, FastAPI, NumPy, SQLite and vanilla JavaScript. It validates daily-price datasets, compares causal momentum/mean-reversion/walk-forward ridge strategies after costs, tracks portfolio risk and saves reproducible experiments with CSV/JSON exports. Generated results currently use synthetic data; continuous paper execution and real-market model-quality evaluation are planned.

## Three resume bullet options

1. Built SignalForge, an end-to-end local quantitative research platform with FastAPI, NumPy, SQLite and JavaScript, connecting validated price ingestion, three strategy models, portfolio accounting and immutable experiment exports.
2. Implemented execution-aligned walk-forward ridge evaluation, delayed fills, fee/slippage modeling and volatility-targeted fractional sizing; generated reproducible cost-sensitivity and block-bootstrap reports with explicit holdout limitations.
3. Verified a research API with 259 backend tests, 25 frontend tests and 80-check real-HTTP workflows; added atomic experiment batches, resource limits, installed-wheel verification and Windows/Linux CI configuration.

Use the verified count in PROGRESS.md if tests subsequently change. CI configuration is not a remote CI success. Docker scaffolding is not a deployment. Do not add PostgreSQL, React, scikit-learn, XGBoost, live paper trading, real crypto evaluation or real users to these bullets: they are not implemented or demonstrated in this version. Measured market-model quality would strengthen the second bullet more than adding framework names.

## Five likely interview questions and model answers

### 1. How do you prevent look-ahead leakage?

Features at close t use prices through t. The signal fills at t+1, so its target is the return from t+1 to t+2. Ridge feature row i is paired with return i+2; a fit at t ends at feature row t-2, whose label is known at t. Scaling uses the same eligible training rows only. Tests perturb future data and check earlier behavior. This supports the implemented timing contract, while repeated human tuning against test dates remains a separate selection risk.

### 2. Why SQLite rather than PostgreSQL, and what does concurrency guarantee?

The product currently serves one local user. SQLite provides durable transactions and simple operation without a separate service. Connections are owned per operation, WAL supports concurrent reads, and write-time quotas plus batch inserts run inside transactions. Comparisons save all three strategies or none. SQLite still has one writer, calculations occupy worker threads, and the two-job semaphore is per process. Multiple users or durable worker processes would justify revisiting storage/job isolation.

### 3. What do your results establish about the model?

They establish that the implemented pipeline produces persisted, reproducible synthetic cost/risk reports. In the generated baseline, all three full evaluation returns are negative after the configured costs, and intervals are wide. This does not establish real-market predictive quality. My next evaluation would log time-aligned forecasts on source-attributed real data, compare held-out MAE/MSE with naive predictors, then evaluate net trading outcomes separately. Ridge here is a regressor, not a calibrated classifier.

### 4. How realistic are your fees and risk controls?

Fees/slippage are proportional haircuts on pre-cost traded notional at delayed closing marks, on both entry and exit. Sizing supports fractional positions, a maximum closing weight and trailing-volatility targeting. The portfolio reconciles cash, market value and average-cost P&L. It does not model spread dynamics, market impact, partial fills, funding, intraday stops or liquidity. Warnings do not automatically stop trading, and closing targets can be exceeded before the next rebalance.

### 5. How would you turn this into reliable paper trading?

I would start with deterministic bar-event replay and persistent session/order/fill/ledger/checkpoint tables. Stable event IDs and unique constraints make duplicate input idempotent; fills, cash updates and checkpoint advancement commit atomically. Crash/restart and duplicate-event tests must reproduce the batch backtest before a network feed is attached. Then I would add finalized-bar ingestion, stale-feed rejection, retries, risk rejection reasons and monitoring. All orders would stay simulated; this is a proposed extension rather than a current capability.

## Further questions to prepare

- Why does final-test status say prequential, and how would a locked model evaluation differ?
- Why can reported trade count differ from fills and from the number of profitable bars?
- Which headline metrics cover full history, and which research metrics share evaluation dates?
- How do bootstrap block length, dependent returns and repeated model selection affect interpretation?
- Why can a lower-volatility allocation have more rebalancing costs?
- Which requests are authenticated? Why are Host/CORS checks insufficient for a public service?
- How did you detect a wheel missing assets or a Windows launcher leaving a child process?
- How would you measure throughput, memory and recovery without inventing an SLA?
- What schema migration and replay-parity tests would the next paper-execution increment require?
- What would make PostgreSQL, React or a separate worker worth their operational cost?
