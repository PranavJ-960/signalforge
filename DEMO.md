# SignalForge demo

## Prepare

From the repository root, install once:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c constraints.txt ".[dev]"
```

Create real, isolated evidence without running a network server:

```powershell
.\.venv\Scripts\python.exe scripts/build_results.py --output-dir data/recruiter-demo
```

The output directory must be new. It contains `experiments.db`, ten saved experiments, their ten daily CSV and ten JSON exports, `summary.json` and a generated `RESULTS.md`. Use a new directory name for another run; the normal research database is untouched. All prices are synthetic. `--report RESULTS.md --summary docs/evidence/results.json` explicitly refreshes the review artifacts if desired.

Open this generated database in the application on an independent loopback port:

```powershell
$env:SIGNALFORGE_DB = Join-Path (Get-Location) 'data\recruiter-demo\experiments.db'
.\.venv\Scripts\python.exe -m uvicorn signalforge.app:app --host 127.0.0.1 --port 8010 --limit-concurrency 32 --timeout-keep-alive 5 --no-proxy-headers
```

Open **http://127.0.0.1:8010**. Port 8000's existing service can remain running. The standard startup command is `python -m signalforge` on port 8000 after installation/activation; this demo uses 8010 to keep it separate. Stop with Ctrl+C. In the same shell afterward, `Remove-Item Env:SIGNALFORGE_DB` clears this process's override; it does not delete data.

## 90-second walkthrough script

| Time | Action | Explanation |
| --- | --- | --- |
| 0-15s | Open overview and select SYNTH | "This is a local historical research platform. The dataset here is artificial, so I use it to demonstrate correctness rather than claim market profitability." |
| 15-30s | Open a baseline saved experiment in history | "Each experiment records configuration, dataset fingerprint, engine version and seed. Features at t produce a fill at t+1; that holding earns the following interval." |
| 30-45s | Inspect research periods and comparison | "All three models share evaluation dates. Ridge updates only from available labels. Reporting splits do not certify an untouched holdout." |
| 45-60s | Compare baseline versus zero/stress cost records | "The same strategy can change substantially after fees. The checked-in results include negative findings and uncertainty bounds." |
| 60-75s | Open Evidence sized risk / portfolio panel | "This historical book reconciles cash, shares and P&L, with capped fractional sizing and volatility targeting. Warnings are monitoring flags, not guaranteed protection or live order controls." |
| 75-90s | Download CSV/JSON, refresh/reopen a saved run | "The result persists in SQLite and exports exactly. Continuous paper execution and real-market forecast-quality evaluation are the next increments." |

This is a recording plan, **not a claim that a video or visual browser verification has been completed**. Use MANUAL_TESTING.md before recording. Avoid displaying proprietary dataset names, terminal history or private file paths.

## Repeatable verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp=data/demo-tests -W error::RuntimeWarning
node --test tests/frontend.test.cjs
.\.venv\Scripts\python.exe scripts/smoke_test.py --installed
```

Smoke uses its own short-lived HTTP servers and temporary database. On Windows its owned process-tree cleanup requires normal permission to stop its own child processes; a restricted execution sandbox may require approval. It never selects other servers by process name or port. The browser checklist and Docker checks remain separate evidence requirements.
