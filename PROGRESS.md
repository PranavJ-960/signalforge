# SignalForge progress

## Status

Milestones 1-8 are complete for the local historical-research scope. **Stopped after Milestone 8.** The original continuous crypto paper-trading goal remains future work, explicitly mapped in ROADMAP.md. No commit, push, credential use, architecture replacement or database migration was performed.

Audit date: 2026-12-13. Local environment: Windows / PowerShell, Python 3.13.12, Node 24.15.0.

The complete findings and priorities are in [AUDIT.md](AUDIT.md).

## Milestone 1 — baseline and correctness audit

### Inspection

- Ran `git status --short`, `git ls-files`, `git diff --check`, source-file inventory (`rg --files --hidden` with generated/ignored directories excluded), `Get-ChildItem -Force`, and repository-local `AGENTS.md` discovery.
- Read README, pyproject, Docker/Compose/CI/ignore files, every Python module, all six static assets and every original Python/JavaScript test using `Get-Content` (UTF-8 explicitly selected on follow-up reads).
- Inspected the existing database using `sqlite3.connect(...?mode=ro, uri=True)`: `PRAGMA integrity_check`, `PRAGMA user_version`, `PRAGMA foreign_key_check`, dataset/run counts, saved engine versions and stored field inventories. Initial state: schema 1, integrity `ok`, no FK violations, one dataset, five runs. Main-file hash was unchanged by inspection.
- Saved pre-edit copies of all 24 original source/configuration/test files in ignored `data/m1-audit-baseline/`. Generated wheel/build/test outputs were inventoried and preserved.
- `Get-Command docker -ErrorAction SilentlyContinue` found no Docker executable. No Docker execution was attempted.

Git has no tracked files or commits in this checkout; all original source was already untracked. Therefore ordinary `git diff` cannot describe these edits. A Python `difflib.unified_diff` review against the pre-edit snapshot identified exactly three modified existing files, listed below. A supplementary whitespace check included untracked files. Nothing was staged.

### Exact verification commands and results

Run from `C:\Users\prana\signalforge`:

```powershell
# Original baseline
python -m pytest -q -p no:cacheprovider --basetemp=data/m1-baseline-tests
node --check signalforge/static/app.js
node --check signalforge/static/docs.js
node --test tests/frontend.test.cjs
git diff --check

# Regression reproduction, before fixing request-validation serialization
python -m pytest tests/test_http_contract.py -q -p no:cacheprovider --basetemp=data/m1-contract-before

# Real server / all API operations / persistence across restart
python scripts/smoke_test.py

# Complete final backend suite
python -m pytest -q -p no:cacheprovider --basetemp=data/m1-final-tests

# Final syntax and frontend checks
node --check signalforge/static/app.js
node --check signalforge/static/docs.js
node --check tests/frontend.test.cjs
node --test tests/frontend.test.cjs
python -m compileall -q signalforge tests scripts
git diff --check
git status --short
```

| Check | Result |
| --- | --- |
| Original backend baseline | 34 passed, one visible Starlette/httpx deprecation warning |
| Original frontend baseline | 4 passed |
| New contract tests before fix | 3 failed, 7 passed; failures exposed inconsistent errors for NaN/Infinity/-Infinity |
| Final complete backend suite | **44 passed**, one visible Starlette/httpx deprecation warning |
| Final frontend suite | **4 passed** |
| Live HTTP smoke test | **47 HTTP checks passed**, all **9 API operations**, all **3 strategies** |
| Live persistence/export/delete | Passed across an actual server restart; all numeric CSV fields checked against run JSON |
| JavaScript syntax (3 files) | Passed |
| Python compile check | Passed |
| `git diff --check` | Passed; supplemented because source is untracked |
| Source snapshot diff | Reviewed; engine, storage, ingestion, frontend and original tests unchanged |
| Supplemental whitespace check | Passed on all 27 source/config/documentation files present before this progress file |
| Formatter / linter / type checker | Not configured; no such checks claimed |
| Browser visuals / real-browser interactions | Not verified; frontend tests are DOM-double unit tests |
| Docker / remote GitHub Actions | Not executed here; Docker unavailable, no remote run claimed |

Workspace-local, fresh test directories were used intentionally to avoid the previously observed Windows temporary-directory permissions issue. No test was skipped or marked expected-to-fail. The live test starts Uvicorn on loopback with an isolated database, verifies the whole workflow, restarts its own process, then verifies deletion and source-data retention. It never connects to `data/signalforge.db`. Its own temporary fixture is cleaned up afterward.

The server startup command executed by the smoke script is:

```text
<sys.executable> -m uvicorn signalforge.app:app --host 127.0.0.1 --port <dynamically selected free port> --no-access-log
```

`SIGNALFORGE_DB` is set only in that child process environment to the script's temporary database. Both test server instances were stopped after verification; no statement that a new interactive server remains running is intended.

### Files changed

Modified existing files:

1. `signalforge/app.py`: add a JSON-safe request-validation handler that retains field locations/messages/types and omits raw inputs. This fixes the reproduced serialization error contract without changing research calculations or storage.
2. `.github/workflows/ci.yml`: add the real HTTP smoke test to the existing OS/Python matrix.
3. `README.md`: document the smoke command, data isolation and audit/progress documents.

New files:

1. `tests/test_http_contract.py`: ten cases covering every model's CSV import/run/detail/export/delete lifecycle, invalid-input storage safety, non-finite JSON errors and previously uncovered offline-doc assets.
2. `scripts/smoke_test.py`: reproducible real HTTP coverage, exact CSV verification and database restart checks, isolated from existing user data.
3. `AUDIT.md`: complete baseline report, quantitative/security/UI/testing/deployment risks and prioritized resume improvements.
4. `PROGRESS.md`: this status, command and evidence log.

No existing files were deleted. No existing experiment was deleted. The dataset schema, engine version, strategy timing and all original tests were preserved.

### Remaining issues and next milestone

- Expanded quantitative edge-case and train/test separation review is pending Milestone 2. Missing calendar/session policy, full-period versus post-warmup comparability, direct-engine input validation and numerical stress coverage are the first priorities.
- Sortino/Calmar/trade-ledger statistics, explicit untouched test results, rolling/monthly metrics, intervals and common-period comparisons are pending Milestone 3.
- Portfolio accounting/risk rules, accessible dashboard improvements, deeper API hardening and packaging/presentation remain in their requested milestones.
- The test-client deprecation warning is still present and unsuppressed. Future dependency maintenance should address it without an unnecessary runtime rewrite.
- No formatter, linter or type-check configuration exists. Dependency transitive pins/base-image digest are not locked.
- Docker is unavailable; CI changes are locally exercised through their commands but not remotely executed. Browser visual verification remains outstanding.

**Milestone 1 checkpoint:** awaited confirmation for Milestone 2. The user subsequently authorized it with “proceed.”

## Milestone 2 — quantitative correctness

### Review and implementation

Re-read the engine, ingestion, existing numerical tests, packaging configuration and Milestone 1 findings before editing. Recorded an ignored pre-edit source snapshot in `data/m2-audit-baseline/` and the existing research database's SHA-256. No existing data was changed.

Preserved signal definitions, close-to-close execution delay, ML feature/label alignment, rolling refit cadence, cost convention, benchmark convention and SQLite schema. Added:

- Input validation inside the public `backtest()` entry point, matching CSV validation, and validation of direct `signals()` price vectors. Missing/invalid prices or dates now fail before arithmetic, including for direct Python callers.
- An explicit cumulative-underflow guard. An extreme repeated-loss path previously flattened at zero; it is now rejected instead of producing a misleading finite report.
- Cost-total and risk-statistics overflow checks. Non-representable values fail explicitly; undefined ratios remain JSON `null`.
- A small `return_statistics()` helper for sample volatility/Sharpe and zero-target Sortino. Downside deviation is the square root of the mean squared negative part over **all** evaluation bars; ratio denominators at most `1e-12` are undefined.
- Log-difference CAGR calculation with finite-result checking, replacing the arbitrary log-growth cutoff of 700. An unrepresentable annualized result is `null` while finite equity remains available.
- Engine version **1.1.0**, with no rewriting of historical results. A compatibility test verifies older metric shapes can still be read/exported without Sortino.
- A README methodology section specifying feature times, target times, training/scaling boundaries, execution, fees/slippage, missing-session assumptions, ratio definitions, seeds and version compatibility.

### Coverage of the requested correctness cases

| Requested case | Regression evidence |
| --- | --- |
| 1. Signal timing | Both rule strategies: close-t signal, no same-close position |
| 2. Position timing | Fill at t+1, first earned return ending t+2, delayed exit, final signal/fill conventions |
| 3. Entry/exit fees | Hand-calculated flat-price fills plus exit fees on current marked value |
| 4. Slippage | Separate fee-only, slippage-only and combined-cost cases |
| 5. Missing dates | Missing/blank/null date fields rejected; observation gaps accepted without filling/mutation |
| 6. Duplicate dates | Duplicate and decreasing date rejection, including direct-engine calls |
| 7. Missing prices | Missing/blank/null close fields rejected before simulation |
| 8. Zero/negative prices | Direct-engine, vector-helper and ingestion coverage |
| 9. Large movements | Representable jump, total-loss rounding, cumulative overflow/underflow and annual-growth overflow |
| 10. Insufficient history | Exact minimum boundary for all models and 20 evaluation bars |
| 11. Empty datasets | Empty import/header-only/short import and empty direct-engine input |
| 12. Constant prices | All three models: unchanged capital, zero risk/costs and undefined ratios |
| 13. Benchmark | Exact price-relative buy-and-hold series unaffected by strategy fees/slippage |
| 14. Drawdown | Independent peak/trough arithmetic and existing running-peak consistency test |
| 15. Sharpe/Sortino | Independent formulas; flat, positive-only, negative-only, zero mean, tiny denominator and invalid/overflowing input cases |
| 16. No look-ahead | Existing three-model future mutation test plus refit/execution-boundary prefix comparisons |
| 17. Label horizon | Independent first-fit horizon test plus all rolling-fit training-equation checks |
| 18. Walk-forward separation | Inspect every fit's normal equations, labels ending no later than fit time, training-only means/scales, fixed 20-bar refit cadence |
| 19. Reproducibility | Fixed private demo seed and all-model results unchanged by global Python/NumPy seed changes |

These checks support temporal correctness, not a claim of profitable strategies or successful model selection. No new investment performance claim is made.

### Commands and results

```powershell
# Confirmed Milestone 1 baseline before making changes
python -m pytest -q -p no:cacheprovider --basetemp=data/m2-baseline-tests

# New specifications against old engine, before implementation
python -m pytest tests/test_quant_correctness.py -q -p no:cacheprovider --basetemp=data/m2-regressions-before

# Targeted verification after implementation
python -m pytest tests/test_quant_correctness.py tests/test_engine.py tests/test_api.py -q -p no:cacheprovider --basetemp=data/m2-targeted-after -W error::RuntimeWarning
python -m pytest tests/test_quant_correctness.py -q -p no:cacheprovider --basetemp=data/m2-expanded-regressions -W error::RuntimeWarning

# Complete final suite and actual HTTP workflow
python -m pytest -q -p no:cacheprovider --basetemp=data/m2-final-tests -W error::RuntimeWarning
python scripts/smoke_test.py

# Syntax, frontend and whitespace checks
node --check signalforge/static/app.js
node --check signalforge/static/docs.js
node --check tests/frontend.test.cjs
node --test tests/frontend.test.cjs
python -m compileall -q signalforge tests scripts
git diff --check
```

| Check | Result |
| --- | --- |
| Original baseline | 44 backend cases passed |
| New initial specifications against old engine | 29 failed, 28 passed; failures included direct-input validation/underflow defects and not-yet-implemented Sortino specifications |
| Targeted engine/API suite after first fixes | 74 passed |
| Expanded new quantitative suite before final two edge cases | 74 passed |
| Complete final backend suite | **120 passed** (44 prior cases + 76 new cases) |
| Frontend suite | **4 passed** |
| Live HTTP smoke | **47 checks passed**, all nine API operations and three models, export/restart/delete verified |
| Runtime warnings | Escalated to errors for final backend suite; no RuntimeWarning occurred |
| Existing test-client deprecation | One visible Starlette/httpx warning remains; not suppressed |
| JavaScript/Python syntax | Passed |
| Formatting/lint/type tools | None configured; whitespace and syntax checked without claiming those tools ran |

Additional read-only baseline comparison loaded the saved pre-edit engine and recalculated all three demo models: every equity/position/signal/cost/benchmark series was identical; previous numeric metrics agreed within `1e-12`. Sortino and additional warnings are new. The normal database's SHA-256 remained unchanged.

Because files are still untracked, reviewed Python `difflib` source diffs against the pre-edit snapshot and separately checked whitespace for untracked files. No staging or commit was used to obtain a diff.

### Files changed

- `signalforge/engine.py`: direct-call validation, risk-statistics helper/Sortino, numerical guards, stable CAGR, version 1.1.0 and explicit observation-date warning.
- `tests/test_quant_correctness.py` (new): 76 numerical/data/temporal/compatibility regression cases.
- `tests/test_api.py`: compare the returned engine version with the engine's declared version rather than a stale literal.
- `README.md`: expanded methodology and exact missing-data, training, cost, metric and reproducibility conventions.
- `PROGRESS.md`: this checkpoint and verification record.

### Remaining limitations / next checkpoint

- Missing trading sessions are not inferred from a calendar. Valid observation gaps remain accepted and bar-based annualization can be misleading with incomplete vendor data.
- Walk-forward forecasts use only known labels, but there is no untouched parameter-selection holdout report yet. Common-period strategy comparison and fuller research output remain for Milestone 3.
- Sortino is available in new saved/API metrics; dashboard presentation and the other requested statistics remain for Milestone 3.
- Fee/slippage haircuts approximate execution costs; no order-book, liquidity or share accounting was introduced.
- Browser visuals, Docker execution and remote CI remain unverified in this environment. Existing local-only security assumptions still apply.

**Milestone 2 checkpoint:** awaited confirmation for Milestone 3. The user subsequently authorized it with “proceed.”

## Milestone 3 — stronger quantitative research output

Audit date: 2026-12-14. Reviewed the current engine, store, HTTP routes, dashboard, test harness, smoke script and prior progress before editing. Saved an ignored source snapshot and database hash in `data/m3-audit-baseline/`.

### Implemented

- Added `signalforge/research.py`, a post-simulation analytics layer. It does not feed metrics, intervals, partitions or future outcomes into signal generation.
- Every new saved run contains dataset name, user-supplied symbol/date range/fingerprint, strategy name, complete parameters, chronological period descriptors, initial ridge-fit provenance, random seed, engine/Python/NumPy versions and the existing creation timestamp.
- Added consistent evaluation-period total/annualized return, volatility, Sharpe, Sortino, Calmar, maximum drawdown, completed-trade count, win rate, profit factor, turnover, cost, benchmark return and drawdown durations. Existing top-level metric scopes and daily CSV columns remain compatible.
- Added a trade ledger distinguishing completed/open positions. Round-trip P&L includes entry and actual exit costs; open positions have no hypothetical liquidation. Period trade statistics exclude boundary-crossing trades, while marked period returns still carry their positions.
- Added trailing-window Sharpe/volatility, observation-based drawdown duration, monthly compounded strategy/benchmark returns, and seeded 95% circular moving-block bootstrap intervals for return, annualized return and Sharpe. Sampling is batched to bound temporary memory.
- Added chronological development/training, validation and final-test reporting partitions, with separately recorded adaptive/prequential test performance and test confidence intervals. Exploratory-only mode reserves no test segment and warns explicitly.
- Added warnings for fewer than ten completed evaluation/test trades, exploratory-only reports, matched-period benchmark underperformance, short/degenerate bootstrap intervals and unrepresentable compounded metrics.
- Added `POST /api/comparisons`: three strategies share the evaluation start required by the longest warmup. All calculate before a single atomic SQLite batch write. Stored comparison IDs restore the latest common-period table after refresh; partial groups are identified after deletions.
- Added `GET /api/runs/{id}/report`, downloading full saved JSON including analytics. Existing CSV export remains unchanged; legacy JSON export also works.
- Updated dashboard controls/report panels, research warnings, split/interval/rolling/monthly/trade tables and comparison history. New seed/split/bootstrap settings are restored from saved parameters. Legacy records show an explanation instead of invented analytics.
- Updated README with API examples, all statistical definitions, metadata/scope conventions and reproducible manual review instructions.

### Interpretation and limitations

The default 60/20/20 split partitions **reporting bars** after evaluation begins. The initial ML training window precedes that period and is recorded separately. Ridge retains its rolling, causal refit schedule, including learning from labels already observed earlier within validation/test periods. Final test status is explicitly `chronological_prequential`, not a certified untouched model-selection holdout. No automatic parameter optimizer or winner selection was added.

Bootstrap intervals condition on observed returns and selected block length. They do not retrain the model or account for selection bias/regime shifts. Short-segment circular intervals can degenerate and trigger a warning. Fewer than ten fully contained round trips is flagged as weak evidence. No trading-performance success claim is made.

Symbols are supplied per run; missing symbols remain `UNSPECIFIED` rather than being inferred from prices. Comparison reports use consistent period scopes; the original dashboard's legacy top-level metrics retain their documented full-sample/evaluation conventions. Browser visuals are not verified. No portfolio sizing/risk controls from Milestone 4 were added.

### Verification commands and results

```powershell
# First full run after the initial reporting implementation
python -m pytest -q -p no:cacheprovider --basetemp=data/m3-initial-suite -W error::RuntimeWarning

# Dedicated accounting/statistical/API regressions
python -m pytest tests/test_research.py -q -p no:cacheprovider --basetemp=data/m3-research-tests -W error::RuntimeWarning

# Expanded intermediate verification
python -m pytest -q -p no:cacheprovider --basetemp=data/m3-full-verification -W error::RuntimeWarning

# Final complete verification
python -m pytest -q -p no:cacheprovider --basetemp=data/m3-final-tests -W error::RuntimeWarning
node --test tests/frontend.test.cjs
python scripts/smoke_test.py
node --check signalforge/static/app.js
node --check signalforge/static/docs.js
node --check tests/frontend.test.cjs
python -m compileall -q signalforge tests scripts
git diff --check
git status --short
```

| Check | Result |
| --- | --- |
| Initial full suite | 119 passed, 1 failed: a stale expected engine-version literal, corrected to the declared version; legacy-read assertions remained in place and the fixture now removes new analytics to represent an actual old shape |
| Initial dedicated research suite | 25 passed |
| Intermediate expanded suite | 145 passed |
| Final complete backend suite | **152 passed**, including 32 new research cases |
| Final frontend suite | **8 passed**, including four new report/configuration/comparison/legacy cases |
| Live HTTP workflow | **69 checks passed**; all **11 API operations**, all three strategies, report downloads, atomic comparison, daily CSV values, restart persistence and deletion |
| Runtime warnings | Escalated to errors; none occurred |
| Existing test-client warning | One Starlette/httpx deprecation warning remains visible and unsuppressed |
| Syntax / compile / whitespace | Passed |
| Browser / Docker / remote CI | Not executed here; no visual/container/remote-run claims |

Regression fixtures independently verify exact trade P&L, costs and trade-boundary exclusions; ratio definitions; seeded/bootstrap block behavior; partition coverage/return compounding; monthly reconciliation; trailing-only rolling values; future-prefix invariance; actual first-fit provenance; common evaluation/test/benchmark dates; invalid split/settings; and atomic rollback after a bad second persistence result.

Additional read-only comparison against the saved pre-Milestone-3 engine confirmed that all three demo equity/position/signal/cost/benchmark series are byte-for-byte numerically identical. Previous numeric metrics agree within `1e-12` for normal standalone runs. The original research database's SHA-256 is unchanged. No existing runs were recomputed, overwritten or deleted. New calculations identify engine **2.0.0**; schema remains version 1.

As the checkout still has no tracked files/commits, ordinary Git diff is supplemented with source diffs against the ignored snapshot and a whitespace check covering untracked files. No staging or commit was used.

### Files changed

New:

- `signalforge/research.py`
- `tests/test_research.py`

Updated:

- `signalforge/engine.py`: reporting configuration, optional validated common evaluation start, analytics attachment and engine version.
- `signalforge/store.py`: atomic batch persistence and compact reporting summaries, preserving old records/schema.
- `signalforge/app.py`: run metadata attachment, comparison API and report download.
- `signalforge/static/index.html`, `signalforge/static/app.js`, `signalforge/static/styles.css`: reporting controls and output/comparison UI.
- `tests/frontend.test.cjs`: report/comparison settings, escaping, legacy and control recovery tests.
- `tests/test_quant_correctness.py`: forward-compatible version assertion and a genuinely legacy-shaped persistence fixture.
- `scripts/smoke_test.py`: all new API operations and comparison restart/delete coverage.
- `README.md`, `PROGRESS.md`: methodology, examples, limitations and checkpoint evidence.

### Next checkpoint

Milestone 4 remains pending: portfolio position sizing, cash/position accounting, volatility targeting, risk thresholds/status and the associated tests. Existing analytics are research/trade reporting, not live orders or a real-money trading system. Local-only trust, missing-calendar assumptions, dependency warning and outstanding browser/Docker verification remain unchanged.

**Milestone 3 checkpoint:** awaited confirmation for Milestone 4. The user subsequently authorized it with “continue.”

## Milestone 4 — risk and portfolio features

Audit date: 2026-12-14. Reviewed the existing engine, research/trade accounting, dashboard and tests before editing. Saved source copies and the normal research database's hash in ignored `data/m4-audit-baseline/`.

### Implemented

- Added `signalforge/portfolio.py` for causal closing-weight sizing, fractional-share/cash accounting, average-cost P&L and risk monitoring.
- Retained the original vectorized all-or-cash path when `position_size=1`, `max_position_size=1` and `volatility_target=null`. Every new run receives a portfolio snapshot and history, including in default mode.
- Added optional fractional target size, closing position cap and trailing-volatility target. Decisions at close t fill at close t+1. Volatility targeting extends effective warmup and common comparison dates when its lookback requires more history. No borrowing, shorting or leveraged mode was introduced.
- Added portfolio value, cash, shares, market value, exposure/gross asset leverage, cost basis, realized/unrealized/total P&L, costs, turnover and decision/latest risk estimates.
- Partial positions rebalance at each close when price drift or sizing decisions require it; actual rebalances incur modeled fees/slippage. Requested pre-cost turnover preserves the existing haircut convention. This is explicitly an approximate cost model rather than a broker's fee-on-executed-shares rule.
- Added drawdown, net observed-bar loss, concentration, pre-rebalance cap-drift and latest volatility-target warnings. Drawdown/loss/concentration thresholds are monitoring only and do not alter trades. Current status, historical warning bars and dated events are distinct.
- Updated research trade-cycle detection to support positive fractional exposure, count full cash→long→cash cycles rather than partial rebalances, and include drift turnover in reporting metrics.
- Added dashboard sizing/threshold controls, neutral/unavailable versus OK/warning status badges, exposure/cash meter, portfolio/P&L/cost/drawdown/benchmark indicators, recent events and closing-book tables. Old records explicitly show missing portfolio analytics without being overwritten.
- Full JSON report export contains the entire portfolio book. Daily CSV columns remain compatible, with `position` representing a closing fractional weight in sized mode.
- Engine version is **3.0.0**; SQLite schema remains version 1. No new dependencies or external services were added.

### Rule and accounting tests

The 35 new backend cases cover hand-calculated fractional entries/exits, fee-only/slippage-only/combined costs, drift rebalancing, partial-sale average cost, completed-cycle P&L, all-strategy conservation with default/fixed/volatility sizing, cash-only size zero, closing cap/gap warnings, insufficient/flat volatility history, causal target lag, current-volatility overshoots, each configured warning, recovery/current versus historical status, monitoring-only invariance, invalid settings/unsupported leverage, future-prefix invariance, saved API/report/CSV/restart compatibility, and common comparison warmup dates.

Conservation checks verify `cash + market_value = equity`, `shares * price = market_value`, and `realized_pnl + unrealized_pnl = equity - initial_capital` within floating-point tolerance. Sized fees are charged on requested pre-cost notional; actual share allocations use equity after costs. This convention is documented rather than described as exact broker execution.

### Commands and outcomes

```powershell
# Existing baseline
python -m pytest -q -p no:cacheprovider --basetemp=data/m4-baseline-tests -W error::RuntimeWarning

# Existing suite after initial portfolio integration
python -m pytest -q -p no:cacheprovider --basetemp=data/m4-existing-suite -W error::RuntimeWarning

# New portfolio specifications and corrected numerical assertions
python -m pytest tests/test_portfolio.py -q -p no:cacheprovider --basetemp=data/m4-portfolio-tests -W error::RuntimeWarning
python -m pytest tests/test_portfolio.py -q -p no:cacheprovider --basetemp=data/m4-portfolio-fixed -W error::RuntimeWarning

# Expanded and final complete backend checks
python -m pytest -q -p no:cacheprovider --basetemp=data/m4-full-verification -W error::RuntimeWarning
python -m pytest -q -p no:cacheprovider --basetemp=data/m4-final-tests -W error::RuntimeWarning
python -m pytest -q -p no:cacheprovider --basetemp=data/m4-final-reviewed -W error::RuntimeWarning

# Frontend, actual HTTP server, syntax and whitespace checks
node --test tests/frontend.test.cjs
python scripts/smoke_test.py
node --check signalforge/static/app.js
node --check signalforge/static/docs.js
node --check tests/frontend.test.cjs
python -m compileall -q signalforge tests scripts
git diff --check
git status --short
```

| Check | Result |
| --- | --- |
| Baseline and first integration | All 152 prior backend cases passed |
| First new portfolio test run | 31 passed, one failed on exact float equality (502.49999999999994 vs 502.5); changed to a numerical tolerance, not a simulation adjustment |
| Corrected dedicated portfolio tests | 32 passed, later expanded to 35 |
| Intermediate expanded backend suite | 185 passed |
| Complete final backend suite | **187 passed** (152 prior + 35 new) |
| First expanded frontend run | 10 passed, one assertion incorrectly expected raw `&` in escaped HTML; corrected to expect `&amp;`, preserving safe rendering |
| Complete final frontend suite | **11 passed** (8 prior + 3 new) |
| Actual HTTP smoke | **78 checks passed**, all 11 API operations; includes a sized/capped/volatility-targeted portfolio, conservation checks, report/daily export, restart/read and deletion |
| Runtime warnings | Treated as test errors; none occurred |
| Dependency warning | One existing Starlette/httpx deprecation remains visible, unsuppressed |
| Syntax, whitespace, source-diff inspection | Passed |
| Real browser, Docker, remote CI | Not executed here; no visual/container/remote-run claims |

Read-only comparison against the saved pre-Milestone-4 engine confirms all three default demo equity, signal, position, cost and benchmark series remain identical. Existing numeric metrics agree within `1e-12`. The original research database's SHA-256 is unchanged; no existing record was altered, migrated, recalculated or removed. Source diffs were reviewed against the snapshot because the repository's original files remain untracked; nothing was staged, committed or pushed.

### Files changed

New: `signalforge/portfolio.py`, `tests/test_portfolio.py`.

Updated: `signalforge/engine.py` (optional sized path, portfolio report/configuration, warmup/version); `signalforge/research.py` (fractional exposure cycles and turnover); `signalforge/app.py` (shared risk-aware comparison warmup); dashboard HTML/JS/CSS; frontend tests; the old-shape compatibility fixture; smoke script; README; and this progress log.

### Remaining limitations / next checkpoint

- Closing-only, single-asset historical simulation. Warnings cannot prevent gaps, intraday losses, concentration or future volatility. There are no automatic warning-triggered exits.
- Shares are fractional and use floating-point arithmetic; no tax lots, cent rounding, currency conversion, order book, liquidity constraints, financing or minimum commissions.
- Daily drift rebalancing can materially increase costs. Volatility targets/caps use lagged observed-bar estimates and do not promise realized risk or intraday caps.
- Browser visual/mobile/keyboard verification and broader UX polish remain Milestone 5. Existing local-only security and calendar-data limitations remain.

**Milestone 4 checkpoint:** awaited confirmation for Milestone 5. The user subsequently authorized it with “continue.”

## Milestone 5 — dashboard and UX polish

Audit date: 2026-12-14. Re-read the dashboard markup, styles, orchestration, frontend tests and prior progress before editing. Saved a pre-edit source snapshot and research-database hash under ignored `data/m5-audit-baseline/`.

### Browser availability and verification limit

Retried browser discovery through `cua.getState()`. The first call reported that the inactive kernel had reset and was not executed; the reinitialized call returned empty app/browser inventories and **“The browser access host is unavailable.”** No browser screenshots, real keyboard/focus interaction, mobile viewport or screen-reader checks were performed. No alternative technology was used to bypass that unavailable browser surface.

Added [MANUAL_TESTING.md](MANUAL_TESTING.md) with exact isolated PowerShell startup on loopback port 8010, artificial CSV fixture commands, desktop/mobile/200%-zoom checks, keyboard/dialog/range/table checks, import/export/history flows, network failure simulation and GET-only recovery. The document explicitly marks these manual checks as unexecuted. Its database override keeps the normal research database separate.

### Implemented UI improvements

- Added an overview explaining SignalForge's purpose, local CSV/synthetic data, research pipeline, saved provenance, full-history versus evaluation metric scopes and interpretation limits.
- Added selected-data context with observed dates/counts and a metric guide. Configuration edits explicitly identify the displayed results as the previous saved snapshot; they do not silently redraw old results as new calculations.
- Improved text sizing/contrast, chart legend visibility, form labels, table readability, status/error hierarchy and responsive reflow. Phone/tablet navigation retains text labels; narrow layouts stack cards and keep wide tables within local scroll regions. These are source changes, not a claim of visually verified rendering.
- Added skip navigation, focusable view headings, explicit input labels/descriptions, named native dialog, range-based chart inspection, exact currency/date readouts, equity sample table, table captions/column scopes and keyboard-focusable table scroll regions. Chart guide/path calculations normalize finite values to avoid SVG coordinate overflow on extreme results.
- Dates use UTC display labels; currency readouts use explicit USD formatting and cents. Undefined numbers display N/A. Currency-denomination assumptions and lack of FX conversion are documented.
- Added persistent workflow/loading/error text, configuration locking while requests are active and duplicate-submit prevention. Native invalid fields open their containing disclosure. Cross-field checks explain insufficient observations, ridge training/history requirements, held-out reporting reserve and positive risk settings before requests.
- Float-valued fields now accept valid API precision rather than arbitrarily rejecting restored decimal parameters through an HTML step mismatch. Integer windows/seeds retain integer input constraints.
- Confirmed single-run saves now cache the returned summary immediately instead of requiring a second history GET that could incorrectly imply the save failed. Import/demo metadata similarly update from confirmed responses. A comparison saved before a follow-up read failure is acknowledged explicitly. Unknown mutation outcomes advise checking saved history before repeating a write.
- Added a visible GET-only **Refresh workspace** action and a recoverable connection banner. No write is automatically retried. Cleared/deleted result state invalidates pending detail responses so stale reads cannot revive it.
- Added loaded-history search by name/symbol/dataset, model filters, creation/name ordering, explicit latest-100 scope, clearer recent-five counts and direct CSV links. Empty states distinguish no records from no matching filters.
- Added evaluation/final-test comparison views with missing-test labels, common-data context and Open actions for saved strategies. Actual costs are correctly described as potentially different despite common execution assumptions.
- Added explicit CSV/JSON download labels and retained all existing result/report paths. The portfolio panel, strategy models, analytics and stored records remain intact.

### Tests and evidence

Added **14 JavaScript cases** covering heading focus, UTC/currency formatting, keyboard-range data inspection, extreme-value SVG paths, history filtering/order without mutation, dirty-configuration labels, locking/double submission, confirmed save without follow-up GET, connection retry, acknowledged comparison save/read failure, insufficient history, absent test metrics, stale detail invalidation, disclosure opening and positive risk constraints.

Added **9 Python/static contract cases** covering unique IDs and accessibility references, input/select label associations, skip/heading targets, keyboard chart/data/download alternatives, named/described import dialog, the six primary foreground/background contrast pairs and delivery of overview/retry controls under existing security headers. These do not simulate layout or claim comprehensive accessibility compliance.

Updated the DOM test double only where needed for focus, disclosure association and asynchronous request sequencing. Its dataset fixture now declares enough observations for valid comparison tests; insufficient-history behavior has a separate explicit test.

```powershell
# Reconfirmed the backend after the first UI changes
python -m pytest -q -p no:cacheprovider --basetemp=data/m5-backend-baseline -W error::RuntimeWarning

# Dedicated static accessibility/markup contracts
python -m pytest tests/test_frontend_contract.py -q -p no:cacheprovider --basetemp=data/m5-static-contract -W error::RuntimeWarning

# Complete final verification
python -m pytest -q -p no:cacheprovider --basetemp=data/m5-final-tests -W error::RuntimeWarning
python -m pytest -q -p no:cacheprovider --basetemp=data/m5-final-reviewed -W error::RuntimeWarning
node --test tests/frontend.test.cjs
python scripts/smoke_test.py
node --check signalforge/static/app.js
node --check signalforge/static/docs.js
node --check tests/frontend.test.cjs
python -m compileall -q signalforge tests scripts
git diff --check
git status --short
```

| Check | Result |
| --- | --- |
| Original backend baseline after initial UI changes | 187 passed |
| New static/HTTP UI contract tests | 9 passed |
| Complete backend suite | **196 passed** (187 prior + 9 new) |
| Complete frontend suite | **25 passed** (11 prior + 14 new) |
| Actual HTTP smoke | **78 checks passed**, all 11 API operations, all models and sized-portfolio persistence/export/delete |
| Python/JavaScript syntax and whitespace | Passed |
| Runtime warnings | Treated as test errors; none occurred |
| Existing dependency warning | One Starlette/httpx deprecation remains visible, unsuppressed |
| Formatter/linter/type checker | Not configured; none claimed |
| Real-browser visual, native interaction and screen reader checks | **Not executed: browser access host unavailable** |

All Python application modules (`signalforge/*.py`) remain byte-for-byte identical to the Milestone 4 snapshot. The normal research database's SHA-256 is unchanged. Engine version remains **3.0.0**: this milestone changes presentation/orchestration, not quantitative calculations or schema. No existing records were edited or deleted. Source diffs were inspected against the ignored snapshot because original project files remain untracked; no staging, commit or push was used. A frontend diff copy is available in ignored `data/m5-frontend-review.diff`.

### Files changed

New: `tests/test_frontend_contract.py`, `MANUAL_TESTING.md`.

Updated: `signalforge/static/index.html`, `signalforge/static/app.js`, `signalforge/static/styles.css`, `tests/frontend.test.cjs`, `README.md`, `PROGRESS.md`.

### Remaining issues / next checkpoint

The exact desktop/mobile layouts, native file/dialog focus behavior, real touch interaction and assistive-technology announcement behavior still require the documented browser checklist. The automated contrast check covers only the primary theme pairs, not every rendered foreground/background. Loaded history remains capped at the latest 100 records. Existing local-only trust and research/market-data assumptions remain unchanged.

Milestone 6 is pending: broader API/security validation, resource limits, file/CSV/parameter handling and explicit trust-boundary review. No credentials or real-money features were introduced.

**Milestone 5 checkpoint:** awaited confirmation for Milestone 6. The user subsequently authorized it with ?continue.?


## Milestone 6 ? API and security review

Audit date: 2026-12-14. Re-reviewed the existing API, persistence, CSV import, configuration models, static serving, frontend escaping, exports, launcher and Docker command before incremental edits. Saved source copies and the normal database hash under ignored `data/m6-audit-baseline/`. No credentials, schema migration, commit or push.

### Findings and changes

- Existing parameterized SQL, generated export filenames, numeric/date-only CSV exports, immutable saved results and escaped frontend metadata were preserved. Added regression coverage for SQL-like metadata, path traversal and names resembling upload paths; supplied filenames are never filesystem destinations.
- Replaced the body accumulator with bounded bytearray handling, early Content-Length checks, streamed byte caps, framing/header consistency checks and a 15-second receive deadline. API mutation bodies require uncompressed UTF-8 JSON, reject duplicate keys and explicitly cap nesting at 64 containers. Security headers and API no-store now cover rejection responses as well as normal responses.
- Restricted trusted hosts to localhost/127.0.0.1, removed the test-only testserver allowance and extended origin checks to API reads and preflights. Cross-site Fetch Metadata is rejected. No CORS allowance was added. Disabled forwarded proxy-header handling in launcher/container/smoke/manual commands. The Python launcher now also uses a 32-connection concurrency limit and five-second keepalive.
- Strict numeric models reject bool/string coercion and unknown parameters. Names reject invalid Unicode/control characters. CSV rejects malformed widths, NUL/invalid Unicode, excessive columns/header lengths/fields, boolean direct-API prices and unrepresentable numeric input. Declared extra columns remain supported and ignored after validation.
- Added safe domain exceptions, generic unexpected-error responses and exception-type-only security logging. Storage exceptions return generic 503 responses. Validation output omits submitted input/context, replaces unknown-field names and caps error count. Expected data errors retain useful safe messages.
- Added trusted-startup budgets: 100 datasets, 500 runs, 256 MiB of logical stored price/result JSON and two concurrent calculation requests per application process. Busy calculations return 429; storage limits return 409. Capacity is rechecked under SQLite write locks; comparison insertion remains atomic. Duplicate datasets at capacity and old databases above newly lowered budgets remain readable; run deletion can free logical capacity. No records are pruned automatically.
- Dataset/run listing now projects compact JSON metadata/metrics in SQLite rather than decoding all histories in Python. SQLite schema stays 1. Local SQLite JSON support was verified (3.50.4).
- Added SECURITY.md and updated README/offline API/manual instructions with the trust boundary, limits, statuses and residual risks. Explicitly documented historical research/paper simulation, no live trading, no broker service and no authentication. No new environment variables or API keys are required.

### Tests and exact verification commands

```powershell
# Integration baseline before adding new security regression cases
python -m pytest -q -p no:cacheprovider --basetemp=data/m6-integration-initial -W error::RuntimeWarning

# Focused security development and correction
python -m pytest tests/test_security.py -q -p no:cacheprovider --basetemp=data/m6-security-tests -W error::RuntimeWarning
python -m pytest tests/test_security.py -q -p no:cacheprovider --basetemp=data/m6-security-fixed -W error::RuntimeWarning

# Complete verification
python -m pytest -q -p no:cacheprovider --basetemp=data/m6-full-suite -W error::RuntimeWarning
python -m pytest -q -p no:cacheprovider --basetemp=data/m6-final-tests -W error::RuntimeWarning
node --test tests/frontend.test.cjs
node --check signalforge/static/app.js
node --check signalforge/static/docs.js
node --check tests/frontend.test.cjs
python -m compileall -q signalforge tests scripts
python scripts/smoke_test.py
python data/m6_verify.py
git diff --check
git status --short
```

| Check | Result |
| --- | --- |
| Backend integration baseline | 196 passed |
| New security regression cases | 55 added; all pass in full suite |
| Complete backend suite | **251 passed**, no skipped or hidden failures |
| Frontend suite | **25 passed** |
| Real loopback HTTP smoke | **80 checks passed**, all 11 API operations, all three strategies, restart persistence |
| Numerical preservation | Six runs: all three strategies, default and sized portfolios; series, metrics, research and portfolio exactly equal to pre-milestone engine |
| Original research database | SHA-256 unchanged |
| Python/JavaScript syntax and whitespace | Passed |
| Runtime warnings | Treated as test errors; none |
| Dependency warning | One existing Starlette/httpx test-adapter deprecation remains visible |
| Formatter/linter/type checker | Not configured; none claimed |

The first focused security run exposed one failure: deeply nested JSON reached field validation (422) instead of the intended malformed-body rejection (400). Depending on Python's recursion ceiling was unreliable; an explicit depth scanner now enforces 64 containers while ignoring bracket characters inside escaped strings. The corrected focused suite passed, followed by the complete 251-test suite. No tests were removed or suppressed.

The ignored preservation/diff helper `data/m6_verify.py` was corrected for its repository import path and to omit generated bytecode from text diffs; it then passed. It writes ignored `data/m6-reviewed.diff`. Source changes were inspected against the snapshot because the original repository files remain untracked. A filename-only source scan for credential-like patterns returned only the security parser's `password` attribute reference; no credential was needed, printed or introduced. This is not a comprehensive secret-history or dependency-CVE audit.

### Files changed

New: `signalforge/errors.py`, `signalforge/limits.py`, `signalforge/security.py`, `tests/test_security.py`, `SECURITY.md`.

Updated: `signalforge/app.py`, `data.py`, `engine.py`, `research.py`, `portfolio.py`, `store.py`, `__main__.py`; `signalforge/static/api.html`; `scripts/smoke_test.py`; `Dockerfile`; `README.md`; `MANUAL_TESTING.md`; this log; and localhost test-client configuration in `tests/test_api.py`, `test_frontend_contract.py`, `test_http_contract.py`, `test_portfolio.py`, `test_quant_correctness.py`, `test_research.py`.

Engine **3.0.0** and the schema are unchanged: quantitative modules only gained expected-domain exception types and strict configuration input validation; numerical behavior for valid inputs is preserved.

### Remaining limits / checkpoint

Single trusted local user only. Local processes can spoof allowed headers; no authentication, tenant separation, per-identity rate limit, hard calculation deadline, process sandbox or disconnect cancellation. The JSON budget excludes SQLite/WAL overhead, metadata and backups; no physical filesystem quota or automatic retention. One worker is required to keep in-memory concurrency assumptions clear. Dataset deletion remains deliberately absent. Valid bounded jobs can still be computationally expensive.

No real-browser or Docker runtime check was possible; no public deployment, external penetration test or dependency-CVE certification is claimed. The existing dependency deprecation remains. Packaging/deployment checks belong to Milestone 7 and were not started.

**Milestone 6 checkpoint:** awaited confirmation for Milestone 7. The user subsequently authorized it with ?continue.?


## Milestone 7 ? packaging and deployment

Audit date: 2026-12-15. Reviewed status, source inventory, pyproject, launcher, smoke harness, CI, Docker/Compose/ignore files and setup documentation. No repository-local AGENTS.md was found. Saved 40 pre-edit files and the normal database hash under ignored `data/m7-audit-baseline/`. Existing application architecture, quantitative modules, schema and records were preserved.

### Implemented

- Verified a genuinely isolated virtual environment (no system site packages), normal non-editable installation and wheel build. Added an installed-package smoke mode: subprocess imports use Python `-I` from outside the checkout, preventing source/PYTHONPATH shadowing. Both smoke modes fetch all six packaged frontend assets and exercise all 11 API operations across restart.
- Added `constraints.txt` recording the tested direct/transitive runtime and development versions. Setup, CI and Docker now use it. This is a resolver constraint set, not a hash lock or container/build-tool lock; untested platforms still require CI evidence.
- CI now checks dependency consistency, installed-wheel smoke, Python compilation and whitespace alongside backend/frontend tests and source HTTP smoke. Added explicit pip cache dependency paths and a 15-minute job timeout. Windows/Linux, Python 3.12/3.13, Node 24 remain configured. No remote Actions run or push was performed.
- Added `.env.example` documenting the optional trusted SIGNALFORGE_DB path; no dotenv loader or credentials are needed. Extended ignore rules to protect .env variants while retaining the example in Git. Docker excludes all such variants from its build context.
- README now includes fresh-checkout/virtual-environment setup, activation-free Windows instructions, runtime-only installation, one-command startup, port-conflict recovery, configuration, architecture/data-flow Mermaid diagrams, reproducible seeded comparison/export example and explicit known limits/deployment status.
- Added clear screenshot placeholders under `docs/screenshots/README.md` with planned synthetic-data desktop/mobile captures. No fabricated images or visual-verification claim.
- Documented Docker build/health/Compose/volume checks for a Docker-equipped machine. Docker was not found locally; no Docker runtime/build success is claimed. Read-only root filesystem, loopback publish, non-root identity and persistent SQLite volume are preserved.

### Failure discovered and fixed

After 80 successful API checks, a Windows virtual-environment run failed to remove its temporary log: terminating the Python redirector could leave the Uvicorn child alive. The smoke harness now stops only its owned Windows process tree by exact Popen PID, checks cleanup failures, and keeps bounded terminate/kill behavior on POSIX. Added four regression tests for owned-PID tree cleanup, surfaced cleanup failures, already-exited processes and POSIX timeout escalation. Verification assertions are explicitly required; `python -O` is rejected rather than silently weakening checks.

The sandbox disallowed taskkill, so sandboxed attempts failed cleanup; rerunning both complete smoke modes with permission outside the sandbox passed, including cleanup. Earlier failed-run server PIDs/ports were recovered from their exact synthetic fixture logs and matched to live command lines before termination. Outside-sandbox access to those sandbox-owned logs was denied, and PowerShell Stop-Process hit an internal error; the verified taskkill fallback successfully stopped the remaining owned processes. No process was selected by name alone and the existing service on port 8000 was left untouched. Ignored diagnostic fixture folders were preserved rather than recursively deleting unrelated data.

The initial dependency download also failed with sandbox WinError 10013. The same install was rerun with permission for network access and succeeded. No tests or errors were hidden. The standalone default launcher bind check found port 8000 already occupied; installed Uvicorn startup was instead verified on dynamic loopback ports. The README documents an explicit secure port-8010 fallback.

### Exact verification commands

```powershell
git status --short
python -m venv data/m7-clean-venv
# First attempt blocked by sandbox networking; same command passed with permission:
./data/m7-clean-venv/Scripts/python.exe -m pip install ".[dev]"
./data/m7-clean-venv/Scripts/python.exe -m pip freeze --exclude signalforge
./data/m7-clean-venv/Scripts/python.exe -m pip install --no-index -c constraints.txt "signalforge[dev]==1.0.0"
./data/m7-clean-venv/Scripts/python.exe -m pip check
python -m pip wheel --no-deps --no-build-isolation --wheel-dir data/m7-dist .
./data/m7-clean-venv/Scripts/python.exe -m pip install --no-index --no-deps --force-reinstall data/m7-dist/signalforge-1.0.0-py3-none-any.whl

# Initial clean-environment baseline, then final expanded suites:
./data/m7-clean-venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp=data/m7-clean-tests -W error::RuntimeWarning
python -m pytest -q -p no:cacheprovider --basetemp=data/m7-final-tests -W error::RuntimeWarning
./data/m7-clean-venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp=data/m7-final-clean -W error::RuntimeWarning
python -m pytest -q -p no:cacheprovider --basetemp=data/m7-reviewed-tests -W error::RuntimeWarning
node --test tests/frontend.test.cjs
node --check signalforge/static/app.js
node --check signalforge/static/docs.js
node --check tests/frontend.test.cjs
python -m compileall -q signalforge tests scripts
# Final successful Windows smoke checks ran outside the restricted sandbox:
python scripts/smoke_test.py
./data/m7-clean-venv/Scripts/python.exe scripts/smoke_test.py --installed

# Ignored local helper extracted/executed the actual README Python example,
# checked wheel contents and source/database preservation, and wrote a diff:
./data/m7-clean-venv/Scripts/python.exe data/m7_verify.py
git diff --check
git check-ignore .env .env.local .env.example
git status --short
```

The helper's initial port-8000 bind check reported the environmental conflict; its corrected run recorded that limitation and passed the remaining checks. The real README example generated three comparison runs and seven CSV/JSON files in an isolated temporary database/output directory. Its reports matched the returned comparison metrics and recorded seed 42. No strategy-performance figures were invented or used to declare success. New run IDs/timestamps are expected between repetitions.

| Check | Result |
| --- | --- |
| Fresh virtual environment install and wheel build | Passed on Windows Python 3.13 |
| Clean environment dependency consistency | No broken requirements |
| Tested dependency constraint matching | Passed offline, no dependency changes needed |
| Original backend baseline | 251 passed |
| Final backend suites, original and clean environments | **255 passed**, including four new teardown regressions |
| Frontend tests | **25 passed** |
| Source-tree HTTP smoke | **80 checks passed**, including cleanup |
| Installed-package HTTP smoke | **80 checks passed**, including cleanup |
| README comparison/export example | Three real saved strategies and seven export files; passed |
| Wheel asset/content inspection | All six assets included; runtime data/tests/environment files excluded |
| Python/JavaScript syntax and whitespace | Passed |
| Application Python modules / original database | Byte-for-byte unchanged / SHA-256 unchanged |
| Existing dependency warning | One visible Starlette/httpx deprecation; no runtime warnings |
| Formatter/linter/type checker | Not configured; none claimed |
| Actual fresh remote clone / remote CI | Not executed: uncommitted local repository, no push |
| Docker / visual browser checks | Not executed: tools unavailable |

### Files changed

New: `.env.example`, `constraints.txt`, `docs/screenshots/README.md`, `tests/test_packaging.py`.

Updated: `scripts/smoke_test.py`, `.github/workflows/ci.yml`, `Dockerfile`, `.gitignore`, `.dockerignore`, `README.md`, `SECURITY.md`, `PROGRESS.md`.

The source application and engine version 3.0.0 are unchanged. Source diffs were inspected against the ignored snapshot (`data/m7-reviewed.diff`) because files remain untracked. No migration, staging, commit, push, credentials or live trading functionality.

### Remaining limits / checkpoint

Linux/Python 3.12 execution and actual GitHub CI await a remote runner. Docker build/Compose/volume ownership and real-browser screenshots/interaction remain unverified. Default port-8000 entry-point startup could not be independently tested while that port was in use; isolated installed-package server startup was tested repeatedly. Dependency versions are constrained, not hash-locked; build tools/base image/OS packages remain outside that set. The existing test-adapter deprecation persists. Single-user/local-only security and quantitative modeling limits still apply.

**Milestone 7 checkpoint:** awaited confirmation for Milestone 8. The user subsequently authorized it and requested an improvement plan against the original crypto research/paper-trading goal.


## Milestone 8 - final portfolio presentation and goal-gap review

Audit date: 2026-12-15. Reviewed the prior progress, working tree, engine/training horizon, research scopes, portfolio conventions, API persistence/export paths, packaging, CI and README before editing. Saved 44 pre-edit files and the normal database hash under ignored `data/m8-audit-baseline/`.

### Delivered artifacts

- Polished README: clear implemented scope, linked architecture/methodology/results/demo/portfolio/roadmap documents, shorter research/UX overview, existing API/setup/deployment instructions retained, secure port-conflict recovery and explicit verification limits. Preserved the previously verified full API reproduction script in `docs/REPRODUCING.md`.
- ARCHITECTURE.md: actual modules, schema, data flow, atomic comparisons, concurrency/admission limitations, packaging and SQLite/frontend tradeoffs. Missing future components are identified explicitly.
- METHODOLOGY.md: exact close/decision/fill/return clock, execution-aligned ridge labels, training-only scaling, refit schedule, cost/sizing/accounting conventions, matched-period scopes, prequential reporting, metrics and conditional bootstrap caveats.
- RESULTS.md plus compact `docs/evidence/results.json`: generated, not hand-entered performance tables; full configurations, dataset fingerprint, source hashes, versions, periods, warnings, seed and confidence bounds.
- DEMO.md: activation-free Windows setup, isolated evidence database on port 8010 and a recruiter-oriented 90-second recording plan. It is not a claim of a completed recording or visual browser check.
- PORTFOLIO.md: concise honest project description, three resume bullet options, five interview questions with answers and additional technical preparation questions.
- ROADMAP.md: current-versus-original-goal matrix and prioritized acceptance criteria for real-data forecast-quality evaluation, persistent replay/paper orders, finalized-bar feed/monitoring and measured operational evidence. No future architecture or implementation is claimed as completed.

### Generated real application evidence

Added `scripts/build_results.py`, a development CLI that calls the actual FastAPI endpoints through a lifespan-aware local client. It needs no server, network, market key or user database. It requires a **new** output directory, creates isolated SQLite persistence, compares all three strategies at 0/10/50 combined one-way cost bps and adds one capped/volatility-sized ridge example. It saves ten experiments, ten full JSON and ten daily CSV exports, a compact summary and generated Markdown. Explicit --report/--summary flags refresh review artifacts; ordinary runs leave repository review files alone.

Initial generation was under `data/m8-portfolio-evidence/`; final review artifacts were generated from `data/m8-final-evidence/`. The SYNTH fixture contains 1,000 artificial weekday observations from 2021-01-01 to 2024-10-31, fingerprint `edf185f4f3965046a987eb03678306cb8e798aa0fa8b2ab31cfc04f44f77cc05`. Matched evaluation covers 852 bars, 2021-07-28 to 2024-10-31. Annualization is 252, initial modeled capital 100,000, seed 42, bootstrap 200 samples/10-bar blocks, reporting split 60/20/20.

Actual baseline evaluation returns at 5 bps fee + 5 bps slippage are momentum -8.30%, mean reversion -14.75%, ridge -0.70%; same-period frictionless benchmark -10.07%. Ridge changes from +10.08% before costs to -0.70% at baseline costs and -34.31% at 50 bps. This demonstrates cost sensitivity on this artificial path, not real-market alpha or forecast quality. Final-test results, full intervals, warnings and sized example are in the generated report. No strategy is declared profitable or selected as a future winner.

### Tests and initial failure

Added four evidence regression cases verifying all saved/exported values against SQLite, matched predeclared cost scenarios, Markdown research-period scope/caveats and refusal to overwrite an existing output directory. Tests explicitly close SQLite connections. The first focused run had one failure because a JSON export was read using Windows' default text encoding, corrupting non-ASCII metadata. Explicit UTF-8 fixed that test; no application data/calculation was changed. The corrected focused suite passed, then both complete environments passed.

The ignored read-only preservation/link helper initially needed its repository import path set explicitly; it was corrected and passed. An invalid README patch format was rejected before changing files; README was then updated incrementally. No tests were skipped or suppressed, and no code failure remains hidden.

### Exact commands and results

```powershell
git status --short
python scripts/build_results.py --output-dir data/m8-portfolio-evidence --report RESULTS.md --summary docs/evidence/results.json
python -m pytest tests/test_evidence.py -q -p no:cacheprovider --basetemp=data/m8-evidence-tests -W error::RuntimeWarning
python -m pytest tests/test_evidence.py -q -p no:cacheprovider --basetemp=data/m8-evidence-fixed -W error::RuntimeWarning
python scripts/build_results.py --output-dir data/m8-final-evidence --report RESULTS.md --summary docs/evidence/results.json
python -m pytest -q -p no:cacheprovider --basetemp=data/m8-final-tests -W error::RuntimeWarning
python -m pytest -q -p no:cacheprovider --basetemp=data/m8-reviewed-tests -W error::RuntimeWarning
./data/m7-clean-venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp=data/m8-clean-tests -W error::RuntimeWarning
node --test tests/frontend.test.cjs
node --check signalforge/static/app.js
node --check signalforge/static/docs.js
node --check tests/frontend.test.cjs
python -m compileall -q signalforge tests scripts
python -m pip wheel --no-deps --no-build-isolation --wheel-dir data/m8-dist .
./data/m7-clean-venv/Scripts/python.exe -m pip install --no-index --no-deps --force-reinstall data/m8-dist/signalforge-1.0.0-py3-none-any.whl
./data/m7-clean-venv/Scripts/python.exe -m pip check
# These two Windows checks ran with permission outside the restricted sandbox
# to allow termination of their own child process trees:
python scripts/smoke_test.py
./data/m7-clean-venv/Scripts/python.exe scripts/smoke_test.py --installed
python data/m8_verify.py
git diff --check
git status --short
```

| Check | Final result |
| --- | --- |
| Focused new evidence cases | 4 passed |
| Complete backend, original and isolated environments | **259 passed** each (255 prior + 4 new) |
| JavaScript frontend suite | **25 passed** |
| Real source HTTP smoke | **80 checks passed**, all 11 API operations, restart/persistence/export/delete |
| Real installed-wheel HTTP smoke | **80 checks passed**, all six packaged assets, same complete workflows |
| Generated evidence | Ten real saved experiments; exports agree with saved results |
| Wheel build/install/dependency consistency | Passed; no broken requirements |
| Python/JavaScript syntax and whitespace | Passed |
| Documentation links / evidence Markdown and source hashes | Passed |
| Original database / all application code and assets | SHA-256 unchanged / byte-for-byte unchanged |
| Engine version / schema | 3.0.0 / 1, unchanged |
| Runtime warnings | Treated as errors; none occurred |
| Existing dependency warning | One visible Starlette/httpx test-adapter deprecation |
| Formatter/linter/type checker | Not configured; none claimed |
| Browser / Docker / remote CI / cloud deployment | Not verified or claimed |

Source diffs were inspected against the ignored snapshot (`data/m8-reviewed.diff`), and added scripts/tests/docs were reviewed directly. All original project files remain untracked; no staging, commit, push, credentials, external market download or database migration.

### Files changed

Updated: `README.md`, `PROGRESS.md`.

New: `ARCHITECTURE.md`, `METHODOLOGY.md`, `RESULTS.md`, `DEMO.md`, `PORTFOLIO.md`, `ROADMAP.md`, `docs/REPRODUCING.md`, `docs/evidence/results.json`, `scripts/build_results.py`, `tests/test_evidence.py`.

### Original goal, priorities and remaining limits

The user clarified that the original target is a crypto research-to-paper-trading system with measurable model quality. The implemented local historical research pipeline is a substantial foundation, but **the entire original product is not yet built**. There is no exchange-data ingestion, continuous paper-order worker, event/order ledger, classifier probability evaluation, real-market forecast benchmark or live monitoring. Synthetic strategy metrics are not a substitute for measured modeling quality.

The selected next path is source-attributed frozen local crypto data with forecast logs/naive baselines and temporal evaluation; then an idempotent persistent bar-event replay/order/fill ledger with batch-backtest parity and crash/restart tests; then finalized-bar ingestion and monitoring. SQLite and the existing frontend remain unless actual workload/product needs justify a change. Exact deliverables and acceptance tests are in ROADMAP.md. Time-series split and baseline/scoring recommendations were checked against primary scikit-learn documentation linked there; those libraries are not claimed as current dependencies.

Browser screenshots/native interaction and Docker execution remain unavailable. Remote GitHub Actions and cloud deployment were not run. The existing service on port 8000 was left untouched; smoke tests used isolated dynamic ports and DEMO.md uses 8010. Single trusted local user only; no authentication, hard job deadlines, physical disk quota or real-money broker integration. Current quantitative, data-quality, selection and dependency-lock limitations remain documented.

**Stopped after Milestone 8. The original eight audit/polish milestones are complete within the documented local-research scope. Roadmap features were not started.**
