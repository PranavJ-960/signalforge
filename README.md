# SignalForge

A local quantitative research workbench for turning daily price data into reproducible experiments. Includes a responsive dashboard, a Python backtest engine, a JSON API, and SQLite experiment storage. Everything runs on your machine; no market-data keys, telemetry, Node build, or external frontend services are required.

**Implemented scope:** local historical research and portfolio simulation. Continuous paper orders, an exchange feed, real-market forecast-quality evaluation and cloud deployment are not implemented or demonstrated. Synthetic examples are not cryptocurrency-market performance.

[Architecture](ARCHITECTURE.md) | [Methodology](METHODOLOGY.md) | [Generated results](RESULTS.md) | [Demo](DEMO.md) | [Resume and interviews](PORTFOLIO.md) | [Next improvements](ROADMAP.md)

## Run

Requires Python **3.12+**. Python 3.13 is the primary development environment.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -c constraints.txt ".[dev]"
python -m signalforge
```

On macOS/Linux, activate with `source .venv/bin/activate`. Open **http://127.0.0.1:8000**. Click **Load synthetic demo**, choose a model, and click **Run backtest**. The demo is a deterministic artificial market, clearly labeled in the application.

Run these commands from a fresh checkout's root directory. If PowerShell blocks activation, use `.\.venv\Scripts\python.exe` instead of `python` for the install/start commands; changing the machine execution policy is unnecessary. On macOS/Linux, the equivalent interpreter is `.venv/bin/python`. For runtime-only installation, use `python -m pip install -c constraints.txt .`; Node and pytest are only needed for development verification. Stop the server with Ctrl+C. If port 8000 is already occupied, leave the existing process alone and use `python -m uvicorn signalforge.app:app --host 127.0.0.1 --port 8010 --limit-concurrency 32 --timeout-keep-alive 5 --no-proxy-headers`; open port 8010 and change the API example base URL accordingly.

The database defaults to `data/signalforge.db` relative to the working directory. Set `SIGNALFORGE_DB` to override it. Runtime data is ignored by Git. No configuration file or credential is required. [.env.example](.env.example) documents the optional path setting; the application does not automatically load `.env` files. Set it in your process environment before startup, for example `$env:SIGNALFORGE_DB = 'data/demo.db'` in PowerShell or `export SIGNALFORGE_DB=data/demo.db` in a POSIX shell.

## Architecture and data flow

```mermaid
flowchart LR
    UI[Vanilla JS / HTML / CSS] -->|same-origin HTTP| API[FastAPI / validation / bounded jobs]
    CLI[Local Python client] --> API
    API --> Engine[NumPy backtest and walk-forward ridge]
    Engine --> Reports[Research and portfolio analytics]
    Reports --> API
    API --> Store[Transactional SQLite store]
    API --> Export[Daily CSV / full JSON report]
```

```mermaid
flowchart TD
    CSV[Local daily CSV or seeded synthetic prices] --> Validate[Strict dates / prices / size validation]
    Validate --> Dataset[Immutable content fingerprint and dataset]
    Dataset --> Features[Features through close t]
    Features --> Signal[Signal at close t]
    Signal --> Execution[Execution at close t+1 with costs]
    Execution --> Returns[Position earns subsequent observed return]
    Returns --> Analytics[Chronological reports / benchmark / risk / bootstrap]
    Analytics --> Save[Atomic saved experiment and provenance]
    Save --> View[Dashboard / comparison / exports]
```

SQLite stores datasets and experiment snapshots in JSON with schema version 1. The application runs as one local process/worker; it has no external database, JavaScript build pipeline, broker or market-data dependency.

## Screenshots - pending capture

Real-browser capture is pending because the browser access host was unavailable. [Screenshot placeholders](docs/screenshots/README.md) specify the overview desktop, results desktop and history mobile captures. These are explicit placeholders, not fabricated screenshots. Follow [MANUAL_TESTING.md](MANUAL_TESTING.md) to capture the running application with synthetic data.

## What you can do

- Import and validate CSV datasets with immutable SHA-256 content fingerprints. Identical data imports reuse the existing dataset.
- Research trend momentum, mean reversion, and a rolling walk-forward ridge regression model.
- Configure lookback, signal threshold, fees, slippage, capital, annualization, and ML parameters.
- Inspect interactive strategy and benchmark equity curves, return, Sharpe, drawdown, CAGR, volatility, exposure, and fill counts.
- Save every completed run with its configuration, dataset snapshot and engine version; reopen or delete experiments.
- Export daily signals, positions, net returns, transaction costs and equity as CSV; retrieve complete run JSON through the API.
- Read execution and evaluation assumptions in the Methodology view.
- Inspect chronological reporting segments, completed/open trade records, rolling risk, drawdown duration, monthly returns and seeded confidence intervals.
- Compare all three strategies over the same dates and download full research reports as JSON.
- Configure capped fractional positions and optional trailing-volatility sizing; inspect cash, shares, realized/unrealized P&L and historical risk alerts.
- Inspect the chart using a pointer or native keyboard range control, read first/last equity samples, and filter/order loaded experiment history.

## Dashboard and browser status

The overview explains selected data, research stages and metric scopes. Configuration edits identify displayed results as a saved snapshot until another run completes. Loading states prevent duplicate submission; error recovery uses GET-only refresh and never silently retries a write. History filters cover the latest 100 loaded runs. Dates use UTC labels and modeled money uses USD; inputs must be consistently denominated because no FX conversion occurs.

The chart has keyboard range inspection, exact readouts and data/download alternatives. Labels, heading focus, skip navigation, disclosures, narrow-screen reflow and primary color contrast have automated source/DOM checks. **Real-browser verification is pending**: the browser access host was unavailable. This is not a visual or accessibility certification. [MANUAL_TESTING.md](MANUAL_TESTING.md) contains the complete checklist.

## Import format

```csv
date,close
2024-01-02,100.50
2024-01-03,101.25
2024-01-04,100.90
```

Supply **60–10,000** observations for one asset. The short example above shows the schema, not a full dataset. Dates must be ISO `YYYY-MM-DD`, unique and strictly increasing. Prices must be finite and between `1e-8` and `1e12`. Column names are case sensitive; additional columns are ignored. UTF-8 BOM is supported. The UI limits files to 1.5 MB; the server limits complete request bodies to 2 MB, including chunked uploads.

Use split/dividend-adjusted daily closes and choose the appropriate bars per year (default 252). The importer validates structure; it cannot certify adjustment quality, vendor accuracy, missing sessions or survivorship bias. No interpolation or automatic sorting hides input problems.

## Methodology and research validity

Features use data through close **t**. Signals generated at t fill at close **t+1** and first earn the return from **t+1 to t+2**. Ridge feature row i targets the return ending at i+2; at prediction t, eligible training features end at t-2 with labels known through t. Scaling uses the training window only, and ridge refits every 20 observed bars.

Momentum uses trailing price change; mean reversion reverses its threshold; ridge uses one-bar return, trailing change and trailing volatility. Fees plus slippage are charged on pre-cost turnover at delayed closing marks, on entries and exits. Cash earns zero. Open positions remain marked without hypothetical liquidation. Fractional sizing supports closing allocation caps and trailing-volatility targets; monitoring warnings do not automatically exit or guarantee risk caps.

Chronological reports default to 60/20/20 development/validation/test observations after warmup. Ridge continues updating from available labels during testing: `chronological_prequential` does not certify an untouched holdout. Use `research.metrics` for consistent evaluation-period statistics; legacy headline metrics mix full-history/evaluation scopes. Buy-and-hold uses matched research dates. Conditional bootstrap intervals do not certify future profitability or correct human strategy selection.

[METHODOLOGY.md](METHODOLOGY.md) documents exact labels, fit windows, accounting, metrics, split boundaries and uncertainty limits. High in-sample Sharpe alone is not a success criterion.

## API

Offline API reference: http://127.0.0.1:8000/docs. Machine-readable OpenAPI: `/openapi.json`.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Database availability and service version |
| GET | `/api/datasets` | Dataset metadata |
| POST | `/api/datasets` | Import `{ "name": "…", "csv": "date,close\n…" }` |
| POST | `/api/datasets/demo` | Create or retrieve deterministic synthetic data |
| GET | `/api/runs` | Latest 100 experiment summaries |
| POST | `/api/runs` | Run and save a validated experiment |
| POST | `/api/comparisons` | Calculate and atomically save all three strategies over common evaluation dates |
| GET | `/api/runs/{id}` | Full configuration, data metadata, metrics and series |
| GET | `/api/runs/{id}/export` | Download daily result CSV |
| GET | `/api/runs/{id}/report` | Download the full saved run and research analytics as JSON (also supports legacy runs) |
| DELETE | `/api/runs/{id}` | Permanently remove an experiment |

Example in Python:

```python
import httpx

with httpx.Client(base_url="http://127.0.0.1:8000", timeout=60) as client:
    response = client.post("/api/datasets/demo")
    response.raise_for_status()
    dataset = response.json()
    response = client.post("/api/runs", json={
        "name": "Ridge baseline",
        "dataset_id": dataset["id"],
        "config": {"strategy": "ridge", "lookback": 20, "train_window": 126},
    })
    response.raise_for_status()
    print(response.json()["metrics"])
```

For a matched-period comparison after the example above, reuse the dataset ID with a new client:

```python
with httpx.Client(base_url="http://127.0.0.1:8000", timeout=60) as client:
    response = client.post("/api/comparisons", json={
        "name": "Common-period baseline",
        "dataset_id": dataset["id"],
        "config": {"symbol": "SYNTH", "random_seed": 42, "bootstrap_samples": 200},
    })
    response.raise_for_status()
    for row in response.json()["rows"]:
        print(row["strategy"], row["metrics"], row["out_of_sample"]["metrics"])
```

Invalid fields return 422; malformed JSON/framing returns 400; missing resources return 404; body timeouts return 408; storage quotas return 409; oversized bodies return 413; unsupported media/compression returns 415; cross-origin API access returns 403; busy research slots return 429; unavailable storage returns 503. Unexpected failures return a generic 500 without internal details. Unknown configuration keys and duplicate JSON keys are rejected. Numeric parameters require JSON numbers, not strings or booleans.

## Verification

```powershell
python -m pytest -q -p no:cacheprovider --basetemp=data/verification-tests -W error::RuntimeWarning
node --check signalforge/static/app.js
node --check signalforge/static/docs.js
node --test tests/frontend.test.cjs
python scripts/smoke_test.py
python scripts/smoke_test.py --installed
python -m pip check
```

Node 24 is used in CI for JavaScript checks, but is not required to run the application. Tests cover data validation, hand-calculated returns and fees, forecast horizon alignment, future-data invariance, deterministic results, warmup metrics, API import/run/export/delete, persistence across restarts, body limits, host checks and cross-origin write rejection. Frontend unit tests exercise initialization, navigation, saved-run restoration, chart paths, escaped names, input conversion and error recovery using a lightweight DOM test double. These do not replace visual browser testing. CI runs on Windows and Linux with Python 3.12 and 3.13.

The API tests use a lifespan-aware test client, following the [FastAPI testing lifecycle](https://fastapi.tiangolo.com/advanced/testing-lifespan/). With the installed Starlette version, its httpx test adapter emits a deprecation warning; the tests currently pass with the pinned httpx version.

The `--installed` variant requires a non-editable installation (`pip install -c constraints.txt ".[dev]"`); it starts the server from an isolated temporary directory with Python `-I`, preventing the checkout or PYTHONPATH from masking missing wheel modules/assets. Both variants run all 11 API operations and fetch all six static assets.

The smoke test starts a real loopback HTTP server on a dynamically selected port and uses a temporary database under `data/`. It covers every API operation, CSV imports, all three strategies, complete exports, persistence after a server restart and deletion. It stops only its own server processes and removes only its own temporary fixture. Your normal research database is untouched. Run it without Python's `-O` option so verification assertions remain active.

See [AUDIT.md](AUDIT.md) for the original baseline review and [PROGRESS.md](PROGRESS.md) for milestone status and exact verification commands.

## Deployment and operations

SignalForge is scoped to **one trusted local user**. The launcher binds only to `127.0.0.1`. There is no user authentication or tenant separation. Host validation, same-origin API checks (including reads), request limits, content security policy, escaped user text and parameterized SQL are included. Proxy headers are disabled by the provided launcher. These controls are not authentication: another local process can call the API. Do not expose this deployment to an untrusted network. A shared service requires authentication, authorization, isolated jobs, per-user quotas, TLS and an explicit data-retention policy. This is a local historical research and paper-simulation application, not a live trading system; it has no broker connection or order service.

Default resource budgets are 2,000,000 request bytes, a 15-second body deadline, two concurrent research requests per application process, 100 datasets, 500 saved runs and 256 MiB of stored dataset/result JSON. Dataset deduplication still works at capacity; comparisons save all three runs atomically or none. Existing records above a newly lowered budget remain readable/deletable. The byte budget excludes SQLite/WAL overhead, metadata and backups; deleting a run does not necessarily shrink the physical file. Budgets can be changed only in trusted Python startup code via `ResourceLimits`, not through the API. Use one worker; the provided Python launcher also limits concurrent HTTP connections to 32.

CSV import accepts 60-10,000 increasing, unique observations, at most 32 nonempty column names of at most 64 characters, and fields of at most 131,072 characters. Every row must match the header width. Declared extra columns are ignored after validation. NUL/invalid Unicode, nonfinite/invalid prices and malformed quoting are rejected. Filenames and names never select filesystem paths. JSON is UTF-8, uncompressed and at most 64 containers deep.

See [SECURITY.md](SECURITY.md) for the trust boundary, tested protections and residual risks. Security controls do not provide hard calculation deadlines, filesystem quotas, authentication or a public deployment boundary.

Docker Compose keeps the published port on loopback and persists SQLite in a named volume:

```sh
docker compose up --build -d
docker compose logs -f
docker compose down
```

The container runs as a non-root user with dropped capabilities and a read-only root filesystem. The image includes a health check. Use one worker for this local SQLite deployment. Direct runtime dependencies are pinned in `pyproject.toml`; `constraints.txt` records the tested direct/transitive development set and is used by setup, CI and Docker. It is not a hash-verified lockfile; build tools, OS packages and the base image remain outside it. Docker execution needs validation on a machine with Docker installed.

SQLite uses WAL and transactional writes. Connections are closed after every operation. To back up, stop the service cleanly, copy `signalforge.db` and any adjacent `-wal` / `-shm` files together, then restart. Restore with the service stopped and verify `/api/health` plus a saved run. Keep backup files private; imported prices and experiments may be proprietary. Deleting a run removes its saved result but retains its source dataset. Dataset deletion is deliberately not exposed.

## Repository map

```text
signalforge/
  app.py           API, lifespan, validation and bounded research jobs
  security.py      HTTP framing/body limits, same-origin policy and safe failures
  limits.py        Trusted local resource budgets
  errors.py        Expected domain and quota failures
  data.py          CSV validation, synthetic data and fingerprints
  engine.py        Signals, walk-forward fitting, simulation and metrics
  research.py      Reporting splits, trade ledger, rolling/monthly risk and bootstrap intervals
  portfolio.py     Causal sizing, cash/share/P&L ledger and risk monitoring
  store.py         SQLite persistence
  static/          Dashboard and offline API reference
tests/             Data, quantitative and API regression tests
.github/workflows/ci.yml
Dockerfile
compose.yaml
```

When changing strategy timing, feature definitions, costs or metric conventions, add a numerical regression test and increment `ENGINE_VERSION`. Existing experiments remain immutable snapshots of their original engine output. Database schema version 1 is initialized automatically; startup refuses a newer schema rather than downgrading it. Future schema changes need explicit migrations and backup/restore tests.

## Reproduce the evidence and demo

[RESULTS.md](RESULTS.md) contains actual API-generated synthetic results: three strategies at 0/10/50 combined one-way cost bps, plus one sized-portfolio example. The [compact evidence](docs/evidence/results.json) retains configurations, periods, warnings, versions and source hashes. It is integration/cost-sensitivity evidence, not a real-market modeling benchmark.

From an activated development environment, generate a new independent database with ten saved experiments and twenty CSV/JSON exports:

```powershell
python scripts/build_results.py --output-dir data/recruiter-demo
$env:SIGNALFORGE_DB = Join-Path (Get-Location) 'data\recruiter-demo\experiments.db'
python -m uvicorn signalforge.app:app --host 127.0.0.1 --port 8010 --limit-concurrency 32 --timeout-keep-alive 5 --no-proxy-headers
```

The output directory must not already exist. Open **http://127.0.0.1:8010**. Your normal research database is untouched. [DEMO.md](DEMO.md) provides activation-free commands and a 90-second walkthrough plan. [docs/REPRODUCING.md](docs/REPRODUCING.md) preserves the complete previously verified API example against a running server.

## Packaging and verification status

A clean Windows Python 3.13 virtual environment was created without system site packages. Installation built the wheel; all 259 backend tests and installed-package HTTP/static-asset checks passed. CI is configured for Windows/Linux and Python 3.12/3.13 with Node 24, dependency checks, backend/frontend tests, source and installed-wheel smoke checks, syntax and whitespace checks. **Remote GitHub Actions has not been run**; no commit or push was made. No remote clone was attempted because the repository has no published URL/committed baseline. Clean-install and outside-source-tree checks provide local packaging evidence.

Docker is not installed in this environment, so image build, Compose configuration/runtime, volume ownership and container health remain unverified. On a Docker-equipped machine run `docker compose config --quiet`, then the documented build/start commands; check `docker compose ps`, `curl http://127.0.0.1:8000/api/health`, open the dashboard and follow MANUAL_TESTING.md. `docker compose down` retains the named data volume; adding `--volumes` deletes it. A container deployment has not been claimed.

Known limitations include single-user local trust without authentication; a single daily asset with closing-only fills; simplified proportional costs and floating-point fractional positions; imperfect market calendars/adjustments; adaptive rather than certified untouched holdouts; conditional bootstrap uncertainty; logical JSON rather than physical disk quotas; and no live trading, job isolation or hard calculation deadline. See the methodology, [SECURITY.md](SECURITY.md) and [PROGRESS.md](PROGRESS.md) for precise limits. The existing Starlette/httpx deprecation is visible, and real-browser layout/accessibility checks remain pending.
