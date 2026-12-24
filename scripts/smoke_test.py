"""Verify every API operation over real HTTP using an isolated temporary database.

Run from any directory: python scripts/smoke_test.py
Never connects to or changes the normal research database.
"""

import argparse
import csv
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def stop_server(process, *, platform=os.name):
    if process.poll() is not None:
        return
    if platform == "nt":
        # Windows venv python.exe can be a redirector with a server child.
        # Kill only this Popen's process tree; never match process names/ports.
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        process.wait(timeout=5)
    else:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


@contextmanager
def server(database, log_path, *, installed=False):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    environment = os.environ.copy()
    environment["SIGNALFORGE_DB"] = str(database)
    command = [sys.executable, *(["-I"] if installed else []), "-m", "uvicorn", "signalforge.app:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log", "--no-proxy-headers"]
    with log_path.open("ab") as log:
        process = subprocess.Popen(
            command, cwd=database.parent if installed else ROOT, env=environment, stdout=log, stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        base = f"http://127.0.0.1:{port}"
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"Server exited with code {process.returncode}")
                try:
                    with urllib.request.urlopen(base + "/api/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except (OSError, urllib.error.URLError):
                    time.sleep(0.05)
            else:
                raise RuntimeError("Local server did not become healthy within 20 seconds")
            yield base
        finally:
            stop_server(process)


class Probe:
    def __init__(self):
        self.base = ""
        self.covered = set()
        self.checks = 0

    def request(self, method, path, payload=None, *, status=200, raw=None):
        body = raw if raw is not None else (json.dumps(payload, allow_nan=False).encode() if payload is not None else None)
        request = urllib.request.Request(self.base + path, data=body, method=method, headers={"Content-Type": "application/json"})
        try:
            response = urllib.request.urlopen(request, timeout=30)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            content = response.read()
            if response.status != status:
                raise AssertionError(f"{method} {path}: expected {status}, got {response.status}: {content[:300]!r}")
            self.checks += 1
            if path.startswith("/api/") and status < 300:
                template = re.sub(r"/api/runs/[0-9a-f]{32}", "/api/runs/{run_id}", path)
                self.covered.add((method.lower(), template))
            if "application/json" in response.headers.get("content-type", ""):
                return json.loads(content)
            return content


def exercise(probe):
    request = probe.request
    request("GET", "/api/health")
    assert request("GET", "/api/datasets") == []
    assert request("GET", "/api/runs") == []
    request("GET", "/")
    request("GET", "/docs")
    for asset in ["index.html", "app.js", "styles.css", "api.html", "docs.js", "docs.css"]:
        request("GET", "/static/" + asset)
    spec = request("GET", "/openapi.json")
    demo = request("POST", "/api/datasets/demo", {}, status=201)
    assert request("POST", "/api/datasets/demo", {}, status=201)["id"] == demo["id"]
    # A second, deterministic fixture exercises the real CSV import route.
    from datetime import date, timedelta
    rows = [{"date": (date(2024, 1, 1) + timedelta(days=i)).isoformat(), "close": 100 + i * 0.05 + (i % 13) * 0.2} for i in range(200)]
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=["date", "close"])
    writer.writeheader()
    writer.writerows(rows)
    imported = request("POST", "/api/datasets", {"name": "Smoke fixture", "csv": output.getvalue()}, status=201)
    assert imported["row_count"] == 200
    assert len(request("GET", "/api/datasets")) == 2
    runs = []
    for strategy in ["momentum", "mean_reversion", "ridge"]:
        run = request("POST", "/api/runs", {"name": f"Smoke {strategy}", "dataset_id": imported["id"], "config": {"strategy": strategy}}, status=201)
        assert run["dataset"]["fingerprint"] == imported["fingerprint"]
        assert request("GET", f'/api/runs/{run["id"]}') == run
        assert request("GET", f'/api/runs/{run["id"]}/report') == run
        content = request("GET", f'/api/runs/{run["id"]}/export')
        exported = list(csv.DictReader(io.StringIO(content.decode())))
        assert len(exported) == 200
        for source, record in zip(run["series"], exported, strict=True):
            assert record["date"] == source["date"]
            for field in record.keys() - {"date"}:
                assert float(record[field]) == source[field]
        runs.append(run)
    assert len(request("GET", "/api/runs")) == 3
    comparison = request("POST", "/api/comparisons", {"dataset_id": imported["id"], "config": {"symbol": "SMOKE", "bootstrap_samples": 100}}, status=201)
    assert len(comparison["rows"]) == 3
    assert len({row["metrics"]["start"] for row in comparison["rows"]}) == 1
    for row in comparison["rows"]:
        run = request("GET", f'/api/runs/{row["run_id"]}')
        assert run["research"]["comparison_id"] == comparison["id"]
        runs.append(run)
    sized = request("POST", "/api/runs", {"name": "Sized risk smoke", "dataset_id": imported["id"], "config": {"position_size": .5, "max_position_size": .4, "volatility_target": .1}}, status=201)
    assert sized["portfolio"]["sizing_enabled"]
    for row in sized["portfolio"]["series"]:
        assert 0 <= row["exposure"] <= .4 + 1e-12
        assert abs(row["cash"] + row["market_value"] - row["equity"]) <= 1e-7
        assert abs(row["realized_pnl"] + row["unrealized_pnl"] - row["total_pnl"]) <= 1e-7
    assert request("GET", f'/api/runs/{sized["id"]}') == sized
    assert request("GET", f'/api/runs/{sized["id"]}/report') == sized
    assert request("GET", f'/api/runs/{sized["id"]}/export')
    runs.append(sized)
    request("POST", "/api/datasets", {"name": "Invalid", "csv": "date,close\n"}, status=422)
    request("POST", "/api/runs", {"dataset_id": "missing"}, status=404)
    request("POST", "/api/datasets/demo", raw=b'{"duplicate":1,"duplicate":2}', status=422)
    request("POST", "/api/runs", {"dataset_id": imported["id"], "config": {"fee_bps": True}}, status=422)
    invalid = request("POST", "/api/runs", raw=b'{"dataset_id":"missing","config":{"fee_bps":NaN}}', status=422)
    assert invalid["detail"][0]["loc"] == ["body", "config", "fee_bps"]
    declared = {(method, path) for path, methods in spec["paths"].items() if path.startswith("/api/") for method in methods}
    # DELETE is checked after reopening the same isolated database.
    return runs, declared


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installed", action="store_true", help="Verify the installed wheel from outside the source tree using isolated Python imports.")
    options = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O: smoke verification requires assertions.")
    (ROOT / "data").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="smoke-", dir=ROOT / "data") as directory:
        database, log_path = Path(directory) / "smoke.db", Path(directory) / "server.log"
        probe = Probe()
        try:
            with server(database, log_path, installed=options.installed) as probe.base:
                runs, declared = exercise(probe)
            with server(database, log_path, installed=options.installed) as probe.base:
                assert len(probe.request("GET", "/api/runs")) == len(runs)
                for run in runs:
                    path = f'/api/runs/{run["id"]}'
                    assert probe.request("GET", path) == run
                    probe.request("DELETE", path, status=204)
                    probe.request("GET", path, status=404)
                    probe.request("GET", path + "/export", status=404)
                    probe.request("DELETE", path, status=404)
                assert probe.request("GET", "/api/runs") == []
                assert len(probe.request("GET", "/api/datasets")) == 2
            assert declared <= probe.covered, f"Unverified API operations: {declared - probe.covered}"
            print(json.dumps({"status": "passed", "installation": "installed package; isolated imports" if options.installed else "source tree", "http_checks": probe.checks, "api_operations_covered": len(declared), "strategies": 3, "restart_persistence": "passed", "database": "isolated temporary fixture; normal research data untouched"}, indent=2))
        except Exception:
            if log_path.exists():
                print(log_path.read_text(encoding="utf-8", errors="replace"), file=sys.stderr)
            raise


if __name__ == "__main__":
    main()
