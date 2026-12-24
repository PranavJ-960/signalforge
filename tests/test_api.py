import csv
import io

import pytest
from fastapi.testclient import TestClient

from signalforge.app import create_app
from signalforge.data import demo_rows
from signalforge.engine import ENGINE_VERSION
from test_data import to_csv


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "test.db"), base_url="http://127.0.0.1") as client:
        yield client


def test_complete_research_workflow_and_persistence(tmp_path):
    path = tmp_path / "persist.db"
    with TestClient(create_app(path), base_url="http://127.0.0.1") as client:
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/api/datasets").json() == []
        dataset = client.post("/api/datasets/demo").json()
        assert dataset["row_count"] == 1000
        assert client.post("/api/datasets/demo").json()["id"] == dataset["id"]
        assert len(client.get("/api/datasets").json()) == 1
        response = client.post("/api/runs", json={"name": "Baseline", "dataset_id": dataset["id"], "config": {"strategy": "ridge"}})
        assert response.status_code == 201, response.text
        run = response.json()
        assert run["dataset"]["fingerprint"] == dataset["fingerprint"]
        assert run["engine_version"] == ENGINE_VERSION
        assert len(run["series"]) == 1000
        assert client.get(f'/api/runs/{run["id"]}').json() == run
        summary = client.get("/api/runs").json()[0]
        assert summary["metrics"] == run["metrics"]
        assert "series" not in summary
        export = client.get(f'/api/runs/{run["id"]}/export')
        assert "attachment" in export.headers["content-disposition"]
        exported = list(csv.DictReader(io.StringIO(export.text)))
        assert len(exported) == 1000
        assert float(exported[-1]["equity"]) == run["metrics"]["final_equity"]
    with TestClient(create_app(path), base_url="http://127.0.0.1") as reopened:
        assert reopened.get(f'/api/runs/{run["id"]}').json() == run
        assert reopened.delete(f'/api/runs/{run["id"]}').status_code == 204
        assert reopened.get(f'/api/runs/{run["id"]}').status_code == 404
        assert reopened.delete(f'/api/runs/{run["id"]}').status_code == 404


def test_csv_import_and_errors(client):
    response = client.post("/api/datasets", json={"name": "Market", "csv": to_csv(demo_rows()[:100])})
    assert response.status_code == 201
    for payload in [{"name": "Bad", "csv": "date,close\n2020-01-01,NaN"}, {"name": "   ", "csv": "x"}, {"name": "Bad", "csv": "x", "unknown": 3}]:
        assert client.post("/api/datasets", json=payload).status_code == 422
    assert client.post("/api/runs", json={"dataset_id": "missing"}).status_code == 404
    assert client.post("/api/runs", json={"dataset_id": response.json()["id"], "config": {"lookback": 252}}).status_code == 422
    assert client.get("/api/runs/nope/export").status_code == 404


def test_body_limit_and_origin_guard(client):
    assert client.post("/api/datasets", content=b"x" * 2_000_001).status_code == 413
    assert client.post("/api/datasets/demo", headers={"origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/datasets/demo", headers={"origin": "http://127.0.0.1"}).status_code == 201
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400


def test_static_app_and_security_headers(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "SignalForge" in response.text
    assert response.headers["x-frame-options"] == "DENY"
    assert "script-src 'self'" in response.headers["content-security-policy"]
    for path in ["/static/app.js", "/static/styles.css", "/docs", "/openapi.json"]:
        assert client.get(path).status_code == 200
    assert client.get("/api/health").headers["cache-control"] == "no-store"
