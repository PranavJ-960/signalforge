"""API contract regressions missing from the original baseline."""

import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from signalforge.app import create_app
from signalforge.data import demo_rows


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "contract.db"), base_url="http://127.0.0.1") as client:
        yield client


@pytest.mark.parametrize("strategy", ["momentum", "mean_reversion", "ridge"])
def test_import_run_export_and_delete_for_every_model(client, strategy):
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=["date", "close"])
    writer.writeheader()
    writer.writerows(demo_rows()[:200])
    imported = client.post("/api/datasets", json={"name": "Contract market", "csv": output.getvalue()})
    assert imported.status_code == 201
    dataset = imported.json()
    response = client.post("/api/runs", json={"dataset_id": dataset["id"], "config": {"strategy": strategy}})
    assert response.status_code == 201, response.text
    run = response.json()
    json.dumps(run, allow_nan=False)
    assert client.get(f'/api/runs/{run["id"]}').json() == run
    exported = client.get(f'/api/runs/{run["id"]}/export')
    reader = csv.DictReader(io.StringIO(exported.text))
    assert reader.fieldnames == ["date", "equity", "benchmark", "drawdown", "signal", "position", "return", "transaction_cost"]
    for original, row in zip(run["series"], list(reader), strict=True):
        assert row["date"] == original["date"]
        for column in reader.fieldnames[1:]:
            assert float(row[column]) == original[column]
    assert client.delete(f'/api/runs/{run["id"]}').status_code == 204
    assert client.get("/api/runs").json() == []
    assert len(client.get("/api/datasets").json()) == 1
    assert client.get(f'/api/runs/{run["id"]}/export').status_code == 404


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_nonfinite_json_has_the_same_validation_contract_as_other_errors(client, value):
    payload = '{"dataset_id":"missing","config":{"fee_bps":' + value + '}}'
    response = client.post("/api/runs", content=payload, headers={"content-type": "application/json"})
    assert response.status_code == 422
    errors = response.json()["detail"]
    assert isinstance(errors, list)
    assert errors[0]["loc"] == ["body", "config", "fee_bps"]
    assert errors[0]["type"] == "finite_number"
    assert "input" not in errors[0]
    assert client.get("/api/runs").json() == []


def test_failed_inputs_do_not_mutate_storage(client):
    assert client.post("/api/datasets", json={"name": "Invalid", "csv": "date,close\n"}).status_code == 422
    assert client.get("/api/datasets").json() == []
    dataset = client.post("/api/datasets/demo").json()
    invalid = client.post("/api/runs", json={"dataset_id": dataset["id"], "config": {"fee_bps": -1}})
    assert invalid.status_code == 422
    assert client.get("/api/runs").json() == []


@pytest.mark.parametrize("path", ["/static/api.html", "/static/docs.js", "/static/docs.css"])
def test_offline_documentation_assets(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.content
