# Reproduce a synthetic research experiment

Start an isolated demo database in one terminal using the installed environment:

```powershell
$env:SIGNALFORGE_DB = 'data/reproducible-demo.db'
python -m signalforge
```

In a second terminal with the same virtual environment, run the Python below from the repository root. It uses the server on port 8000, adds three immutable comparison experiments, and writes reports to a **new** output directory (change the directory name if it already exists). Reusing the database deduplicates prices but intentionally saves new experiment snapshots. This fixture is artificial, not market evidence or an investment recommendation.

<!-- reproducible-example -->
```python
import json
from pathlib import Path
import httpx

output = Path("data/reproduced-comparison")
output.mkdir(parents=True, exist_ok=False)
with httpx.Client(base_url="http://127.0.0.1:8000", timeout=120) as client:
    response = client.post("/api/datasets/demo")
    response.raise_for_status()
    dataset = response.json()
    config = {
        "symbol": "SYNTH", "lookback": 20, "train_window": 126,
        "fee_bps": 5, "slippage_bps": 5, "initial_capital": 100000,
        "annualization": 252, "evaluation_mode": "chronological",
        "train_fraction": 0.6, "validation_fraction": 0.2,
        "random_seed": 42, "bootstrap_samples": 200, "bootstrap_block": 10,
    }
    response = client.post("/api/comparisons", json={
        "name": "Reproducible synthetic baseline",
        "dataset_id": dataset["id"], "config": config,
    })
    response.raise_for_status()
    comparison = response.json()
    (output / "comparison.json").write_text(json.dumps(comparison, indent=2), encoding="utf-8")
    for row in comparison["rows"]:
        run_id, strategy = row["run_id"], row["strategy"]
        for endpoint, extension in (("report", "json"), ("export", "csv")):
            report = client.get(f"/api/runs/{run_id}/{endpoint}")
            report.raise_for_status()
            (output / f"{strategy}.{extension}").write_bytes(report.content)
        print(strategy, row["metrics"]["total_return"], row["out_of_sample"]["status"])
print(output.resolve())
```

Saved JSON contains the complete resolved configuration (including defaults), dataset fingerprint, random seed and software provenance. Reuse these values and the same dependency set to reproduce calculations. Run IDs, comparison IDs and creation timestamps differ; tiny floating-point differences across platforms/BLAS builds can also occur. Compare same-period net metrics and series, not IDs or in-sample rankings. Review warnings and final-test results before interpreting anything.

