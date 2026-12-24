# SignalForge audit — Milestone 1

Scope: review the existing application, establish a reproducible baseline, repair baseline defects, and record the path to the requested research platform. Milestones 2–8 are pending confirmation. No architecture rewrite, database migration, commit or push was performed.

## Inspected baseline

Reviewed every source file in `signalforge/` (including all six frontend assets), every file in `tests/`, README, Python packaging configuration, Dockerfile, Compose, CI, ignore rules and SQLite schema/persistence logic. Also inventoried generated `build/`, `dist/`, package smoke-test output and previous test directories under ignored runtime storage; these are artifacts rather than additional application modules.

The repository has no tracked files or commits: all existing project files were already untracked. They were preserved. A pre-edit copy of the 24 original source/configuration/test files is in ignored `data/m1-audit-baseline/`, allowing changes to be reviewed without staging anything. No repository-local `AGENTS.md` was found.

Python 3.13.12 and Node 24.15.0 are installed. The initial suite contained **34 Python cases and 4 JavaScript cases**, rather than the approximate 26 in the handoff. Both passed. The existing SQLite database was opened read-only: schema version 1, `integrity_check=ok`, no foreign-key violations, one dataset and five saved runs. Inspection did not change its main-file hash. No existing research records were edited or deleted.

## What currently works

- Local FastAPI server, static dashboard, offline API reference and OpenAPI document.
- CSV schema/date/price validation, bounded row counts, BOM support, duplicate-header detection and content fingerprint deduplication.
- Momentum, mean reversion and deterministic rolling ridge signals.
- Explicit next-close execution delay; entry/exit cost haircuts after the closing mark; no leverage or live orders.
- Basic return/risk metrics, equity/benchmark series, saved configuration and engine version.
- SQLite transactions, WAL, connection cleanup, duplicate-import handling and restart persistence.
- Experiment listing, details, daily CSV export and permanent result deletion while retaining source datasets.
- Host checks, same-origin write checks, bounded request bodies, static-file confinement, parameterized SQL, response security headers and escaped user-facing names.
- Existing numerical, future-data-invariance, API and frontend orchestration tests.
- New real HTTP smoke test: all nine API operations, all three models, imports, full CSV values, restart persistence, deletion and static assets.

## Baseline defect fixed

Non-finite JSON values (`NaN`, `Infinity`, `-Infinity`) triggered a serialization failure in the default request-validation response. The general ValueError handler converted that into a 422 string describing the serializer, losing the field location and validation type. This was **not** a 500 in the inspected app.

An explicit request-validation handler now returns JSON-safe `{loc, msg, type}` entries. Raw request values and uploaded CSV text are not echoed. The dashboard already supports this error structure. Three regression cases reproduced the old contract failure before the fix. The simulation, dataset format and persistence schema are unchanged.

## Incomplete research functionality

- No symbol metadata or explicit training/validation/untouched-test partition report.
- No Sortino, Calmar, completed-trade win rate, profit factor, trade ledger or drawdown duration.
- No rolling risk series, monthly/yearly return tables, bootstrap intervals or fair-period strategy comparison.
- No model-selection provenance or explicit stored random-seed/runtime environment manifest. Demo generation has a fixed local seed; ridge fitting is deterministic.
- No position sizing, volatility targeting, realized/unrealized P&L ledger, configurable portfolio risk rules or risk-status panel.
- No executable trading or paper-broker order system. This is a historical research simulator.

## Quantitative correctness risks

1. **Period comparability:** Sharpe/CAGR/volatility/exposure exclude model-specific warmup; full-sample return, drawdown and buy-and-hold do not. Comparing models with different warmups requires a common evaluation interval.
2. **No untouched selection holdout:** rolling fitting avoids future-label training, but repeated model/parameter selection on the displayed history can still overfit. A positive Sharpe does not establish success.
3. **Irregular observations:** dates are ordered and unique, but missing trading sessions are not diagnosed. Annualization and lookbacks count observations rather than using an exchange calendar.
4. **Data provenance:** corporate-action adjustments, missing sessions, stale prices and survivorship bias cannot be established from two-column CSV structure alone.
5. **Numerical stress:** current tests cover one extreme drop and flat prices; cumulative underflow, large jumps, benchmark edge cases and independent metric examples need broader coverage.
6. **Boundary validation:** CSV/API ingestion validates prices; direct calls to the engine assume already-valid rows. Direct Python callers need a documented/validated contract.
7. **Cost convention:** fees and slippage are combined proportional haircuts on marked portfolio value at a fill. There is no share/order-book model, liquidity constraint, financing or nonlinear impact.
8. **Trade semantics:** `fills` counts entries and exits, not completed trades. Open holdings are not forcibly liquidated. Future trade statistics must use an explicit ledger and end-of-sample convention.

Code review and existing tests support the intended close-t feature / close-(t+1) execution / return-ending-(t+2) ML alignment. This is a baseline finding, not completion of the expanded Milestone 2 audit.

## Security risks and assumptions

- **Local single-user trust boundary:** no authentication, authorization or tenant isolation. Loopback binding and loopback-only Docker publishing are essential assumptions; the current app is unsuitable for public exposure.
- Dataset rows and request bodies are capped, but total persisted datasets/runs, CPU work and aggregate storage are not quota-limited. Dataset listing parses all stored price arrays; run listing reads full result JSON before returning summaries.
- Malformed CSV syntax and duplicate headers are rejected, but ragged records with surplus cells need explicit policy and regression coverage.
- Raw ValueError strings are still used for domain failures. Wider exception/error-leak review remains scheduled for Milestone 6.
- Host/origin checks are not a substitute for authentication. Proxy headers, chunked body boundaries, path traversal, invalid parameter types and deletion permissions need expanded adversarial tests.
- SQL operations are parameterized and frontend names are escaped on reviewed paths; this is not a claim of a comprehensive security certification.
- No API keys are required. No credentials were requested. Runtime database data is ignored by Git.

## UI/UX weaknesses from source review

- Several labels use 7–9 px text and muted colors; readability and contrast need measurement.
- Chart inspection is pointer-based; keyboard access and accessible data alternatives are missing.
- The legend disappears at narrower breakpoints. Mobile labels and dense metric cards need actual viewport checks.
- No focused loading/retry flow for each panel; failures after successful saves can be confusing.
- No distinction between training, validation and test performance, no risk warnings based on results, and no results comparison controls.
- History is limited to the latest 100 summaries, without filtering or pagination.
- There are no screenshots, no completed keyboard/mobile visual checklist, and no automated real-browser tests. DOM test doubles cannot establish rendering correctness.

No visual browser verification was performed for this milestone. The earlier browser-host failure remains an unresolved verification gap; browser availability should be retried during Milestone 5.

## Testing gaps

Baseline tests already cover timing, entry/exit costs, a first-fit ML horizon example, future-data invariance, persistence and basic validation. Milestone 1 adds full API/export coverage for every strategy and a real HTTP restart workflow.

Remaining gaps include missing-price/date semantics, empty direct-engine input, separately isolated slippage cases, benchmark math, independent metric edge cases, rolling-fit boundary instrumentation, total storage bounds, realistic browser accessibility and fresh-environment installation. The test client emits one Starlette/httpx deprecation warning; it is visible and not suppressed. No formatter, linter, type checker, coverage threshold or browser-test tool is configured. CI is configured for two OSes and two Python versions but has not been observed running remotely.

## Deployment gaps

Docker is not installed in this environment; container build/start/health checks have not been executed. This is an unavailable verification facility, not a demonstrated Docker code failure.

Runtime direct pins exist, but the transitive dependency graph and Python base-image digest are not locked. Pydantic is imported directly but currently supplied transitively by FastAPI. A fresh virtual environment, installed wheel and recovery/backup exercise need repeatable Milestone 7 validation. Source-distribution/package checks, resource limits, schema migration tests and release/version policy also need work. No `.env.example` is necessary to run the default local workflow; the sole documented override is `SIGNALFORGE_DB`.

## Highest-value resume path

1. **Quant correctness first (Milestone 2):** independent numerical fixtures, execution-horizon alignment, rolling train/test boundary tests and explicit missing-data/metric conventions.
2. **Credible research output (Milestone 3):** common-period benchmarks, untouched test reports, complete trade statistics, uncertainty intervals and reproducible experiment manifests.
3. **Portfolio accounting (Milestone 4):** a tested cash/position/P&L ledger and observable risk rules with precise semantics.
4. **Recruiter demo quality (Milestone 5):** legible, accessible dashboard, clear pipeline explanation, comparable results and verified desktop/mobile workflows.
5. **Engineering evidence (Milestones 6–7):** adversarial validation tests, bounded workloads, reliable packages/containers, CI and documented operating assumptions.
6. **Honest presentation (Milestone 8):** architecture/methodology documents, actual generated results, reproducible demo and interview-ready explanations of tradeoffs.

The existing FastAPI/SQLite/vanilla-JavaScript architecture supports this path. PostgreSQL, React, API credentials and real-money trading are unnecessary for it.
