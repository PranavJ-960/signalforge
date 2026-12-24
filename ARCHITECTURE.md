# SignalForge architecture

SignalForge is an implemented local quantitative research system: CSV or synthetic data -> causal strategy simulation -> research/risk analytics -> transactional saved experiments -> dashboard and exports. It is a single-user application, not a deployed multi-user service or continuous paper broker.

## Components and boundaries

```mermaid
flowchart LR
    Browser[HTML / CSS / vanilla JavaScript] --> HTTP[Same-origin HTTP boundary]
    Client[Local API client] --> HTTP
    HTTP --> API[FastAPI request models and bounded jobs]
    API --> Import[Strict CSV and content fingerprint]
    API --> Engine[NumPy signals and backtest]
    Engine --> Risk[Fractional portfolio and risk flags]
    Engine --> Research[Splits / metrics / bootstrap]
    API --> Store[SQLite transactions and JSON snapshots]
    Import --> Store
    Research --> API
    Risk --> API
    Store --> API
    API --> Files[Daily CSV and complete JSON exports]
```

| File | Responsibility |
| --- | --- |
| `signalforge/app.py` | Application factory, lifespan, typed endpoints, safe expected errors, calculation slots and matched comparisons |
| `security.py`, `limits.py`, `errors.py` | HTTP framing/body/origin boundary, trusted resource budgets and safe domain failures |
| `data.py` | Daily close validation, deterministic synthetic fixture, content fingerprints |
| `engine.py` | Strategy signals, walk-forward ridge fitting, delayed fills, costs, baseline metrics |
| `portfolio.py` | Optional fractional sizing, cash/share accounting, average-cost P&L and monitoring flags |
| `research.py` | Common-period/split reporting, trade cycles, rolling/monthly analytics and seeded block bootstrap |
| `store.py` | Dataset deduplication, immutable results, transactional batch writes, quota enforcement and projected summaries |
| `static/` | Dashboard and offline API reference; no JavaScript bundler or remote scripts |
| `scripts/smoke_test.py` | Real HTTP verification with restart, isolated databases and installed-package mode |
| `scripts/build_results.py` | Actual API-based evidence generation with isolated SQLite persistence and CSV/JSON exports |

## Data and persistence

Schema version 1 has two tables: `datasets(id, name, created_at, fingerprint, rows_json)` and `runs(id, name, created_at, dataset_id, result_json)`, plus the run-creation index. The foreign key ties each experiment to its source dataset. A unique price-content fingerprint deduplicates identical imports. Dataset names/symbols are metadata, not file paths; symbol is chosen per run.

Each operation owns/closes its SQLite connection, enables foreign keys and uses a transaction. WAL permits readers alongside a writer; SQLite still serializes writes. Capacity checks are repeated inside `BEGIN IMMEDIATE` so concurrent writers cannot oversubscribe quotas. A three-strategy comparison computes all results before one atomic batch insert. A failure cannot leave half of a comparison saved. No schema migration was introduced during the audit.

Saved JSON snapshots include resolved configuration, dataset provenance, engine/environment versions, daily series, portfolio history and research output. Reopening an old experiment reads its original output; it does not silently recompute it under new software. JSON projections make listing lighter, while full detail/export still materializes one bounded result. History exposes the latest 100 summaries; datasets cannot be deleted through the API.

## Request lifecycle and limits

The outer HTTP middleware adds security headers and safe unexpected-error responses. Host/origin checks precede body validation; FastAPI validates strict DTOs and cross-field configuration before calculations. Up to two research requests run per process. This bounds admission, not execution duration: endpoints execute synchronous work in worker threads and do not have a durable queue or cancellation on disconnect. A comparison uses one slot and calculates its strategies sequentially. SQLite quotas are shared through the database; in-memory job slots are per process, so one worker is required.

Default limits: 2,000,000 request bytes, 15-second body receive deadline, 10,000 observations, 100 datasets, 500 saved experiments and 256 MiB of logical dataset/result JSON. The Python launcher binds to IPv4 loopback with 32 concurrent HTTP connections, five-second keepalive and proxy headers disabled. These are local resource protections, not authentication or hard CPU/disk quotas. See [SECURITY.md](SECURITY.md).

## Engineering choices

- **SQLite:** adequate transactional persistence for one local research user, simple backup/restore and no credential service. PostgreSQL becomes useful with actual concurrent users/workers, centralized storage or isolation needs; it is not a prerequisite for a credible project.
- **Vanilla frontend:** serves with the Python wheel, works offline and keeps deployment to one process. React would be justified by interface/state complexity and team needs, not by renaming the existing stack on a resume.
- **NumPy ridge:** makes feature scaling, fit windows, target alignment and numerical behavior inspectable. It is a regression baseline, not an XGBoost classifier or production model registry.
- **Immutable snapshots:** reproducibility and provenance take priority over silently updating historical reports. Engine-semantic changes need a version increment and regression tests.
- **JSON histories:** efficient to implement at bounded local scale, but large individual snapshots and quota scans are limitations. Event/order streams would need dedicated indexed tables rather than ever-larger JSON blobs.

## Packaging, testing and deployment

`pyproject.toml` packages Python modules and all six static assets. `constraints.txt` records the tested dependency set; build tools/base image/OS packages and hashes are outside that set. Installed-package smoke uses isolated Python imports from a temporary working directory so checkout files cannot conceal a broken wheel.

Docker/Compose configuration publishes only loopback, uses one non-root worker, drops capabilities, keeps the root filesystem read-only and persists SQLite in a named volume. Docker execution and remote GitHub Actions are unverified. The configured CI matrix is Windows/Linux, Python 3.12/3.13, Node 24. Automated API/static/DOM-double tests do not replace a real-browser check. No cloud deployment, authentication or remote users are claimed.

## Deliberately absent components

There is no exchange ingestion worker, continuous market-data feed, OHLCV schema, event replay/paper-order engine, process-isolated job queue, multi-asset allocation, broker adapter, live orders, classifier calibration, PBO estimator or latency SLA. The path toward the original product is specified separately in [ROADMAP.md](ROADMAP.md). These are future capabilities, not hidden parts of the current architecture.
