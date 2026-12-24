"""Local-boundary, parser, quota and safe-failure regression coverage."""

import asyncio
import csv
import importlib
import io
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from signalforge.app import create_app
from signalforge.data import demo_rows, parse_csv, validate_rows
from signalforge.errors import ResearchInputError, StorageLimitError
from signalforge.limits import MAX_BODY_BYTES, ResourceLimits
from signalforge.security import BodyLimitMiddleware, normalized_origin
from signalforge.store import Store


def csv_text(rows, fields=("date", "close")):
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "security.db"), base_url="http://127.0.0.1") as client:
        yield client


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://127.0.0.1.evil.example", "http://127.0.0.1:9999", "http://evil@127.0.0.1", "http://127.0.0.1/", "http://127.0.0.1:0"])
def test_foreign_or_malformed_origins_cannot_read_or_mutate_api(client, origin):
    for method in ("get", "post"):
        response = getattr(client, method)("/api/health" if method == "get" else "/api/datasets/demo", headers={"origin": origin})
        assert response.status_code == 403
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["cache-control"] == "no-store"
        assert "access-control-allow-origin" not in response.headers
    assert client.get("/api/datasets").json() == []


def test_same_origin_default_port_is_normalized_and_cross_site_fetch_is_denied(client):
    assert client.post("/api/datasets/demo", headers={"origin": "http://127.0.0.1:80"}).status_code == 201
    assert client.post("/api/datasets/demo", headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert client.get("/api/runs", headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert normalized_origin("https://localhost:443") == normalized_origin("https://localhost")
    assert normalized_origin("http://[::1]:80") == ("http", "::1", 80)


def test_duplicate_host_origin_headers_and_foreign_cors_preflight(client):
    assert client.get("/api/health", headers=[("host", "127.0.0.1"), ("host", "evil.example")]).status_code == 400
    assert client.post("/api/datasets/demo", headers=[("origin", "http://127.0.0.1"), ("origin", "http://127.0.0.1")]).status_code == 403
    response = client.options("/api/runs", headers={"origin": "https://evil.example", "access-control-request-method": "POST"})
    assert response.status_code == 403
    assert "access-control-allow-origin" not in response.headers
    assert client.get("/api/health", headers={"host": "testserver"}).status_code == 400


@pytest.mark.parametrize("setting,value", [("lookback", "20"), ("lookback", True), ("fee_bps", True), ("fee_bps", "5"), ("position_size", False), ("random_seed", 42.0), ("bootstrap_samples", "100")])
def test_numeric_coercions_are_rejected_without_saving(client, setting, value):
    response = client.post("/api/runs", json={"dataset_id": "missing", "config": {setting: value}})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == setting
    assert client.get("/api/runs").json() == []


@pytest.mark.parametrize("name", ["bad\x00name", "bad\nname", "bad\x7fname", "bad\ud800name"])
def test_control_and_invalid_unicode_names_are_rejected(client, name):
    # Use explicit JSON escaping so the test client does not itself reject it.
    response = client.post("/api/datasets", content=json.dumps({"name": name, "csv": csv_text(demo_rows()[:60])}), headers={"content-type": "application/json"})
    assert response.status_code == 422
    assert "input" not in response.json()["detail"][0]
    assert client.get("/api/datasets").json() == []


@pytest.mark.parametrize("malformation", ["extra", "missing", "nul", "invalid_unicode"])
def test_unsafe_or_ragged_csv_is_rejected(malformation):
    text = csv_text(demo_rows()[:60])
    if malformation == "extra": text = text.replace("date,close", "date,close,ignored")
    if malformation == "missing": text = text.replace("date,close", "date")
    if malformation == "nul": text += "\x00"
    if malformation == "invalid_unicode": text += "\ud800"
    with pytest.raises(ResearchInputError):
        parse_csv(text)


def test_declared_extra_csv_columns_are_ignored_but_shape_is_enforced():
    rows = [row | {"ignored": '=HYPERLINK("https://invalid.example")'} for row in demo_rows()[:60]]
    assert parse_csv(csv_text(rows, ("date", "close", "ignored"))) == demo_rows()[:60]
    with pytest.raises(ResearchInputError):
        parse_csv("date,close," + ",".join(f"x{i}" for i in range(31)) + "\n")
    with pytest.raises(ResearchInputError):
        parse_csv("date,close," + "x" * 65 + "\n")


@pytest.mark.parametrize("value", [True, False, 10 ** 1000])
def test_boolean_and_unrepresentable_python_prices_fail_cleanly(value):
    rows = demo_rows()[:60]
    rows[1]["close"] = value
    with pytest.raises(ResearchInputError, match="Row 2"):
        validate_rows(rows)


def test_json_duplicate_keys_deep_input_and_unsupported_media(client):
    duplicate = b'{"dataset_id":"missing","config":{"lookback":20,"lookback":21}}'
    assert client.post("/api/runs", content=duplicate, headers={"content-type": "application/json"}).status_code == 422
    deep = "[" * 2000 + "0" + "]" * 2000
    assert client.post("/api/runs", content=deep, headers={"content-type": "application/json"}).status_code == 400
    assert client.post("/api/runs", content="{}", headers={"content-type": "text/plain"}).status_code == 415
    assert client.post("/api/runs", content="{}", headers={"content-type": "application/json; charset=utf-16"}).status_code == 415
    assert client.post("/api/datasets/demo", content="{}", headers={"content-type": "application/json", "content-encoding": "gzip"}).status_code == 415
    assert client.post("/api/datasets/demo", content="{}", headers={"content-type": "application/vnd.signalforge+json"}).status_code == 201


def test_json_depth_scanner_ignores_brackets_and_escaped_quotes_inside_csv(client):
    rows = [row | {"ignored": '[{\\"' * 100} for row in demo_rows()[:60]]
    response = client.post("/api/datasets", json={"name": "Quoted brackets", "csv": csv_text(rows, ("date", "close", "ignored"))})
    assert response.status_code == 201, response.text


def test_validation_responses_bound_and_do_not_echo_unknown_keys(client):
    payload = {f"untrusted_key_{i}": "UNTRUSTED_VALUE_SENTINEL" for i in range(100)}
    response = client.post("/api/runs", json=payload)
    assert response.status_code == 422
    assert len(response.json()["detail"]) <= 20
    assert "UNTRUSTED_VALUE_SENTINEL" not in response.text
    assert "untrusted_key_" not in response.text


def test_unexpected_exceptions_do_not_echo_messages_or_log_them(client, monkeypatch, caplog):
    app_module = importlib.import_module("signalforge.app")
    dataset = client.post("/api/datasets/demo").json()

    def fail(*args, **kwargs):
        raise ValueError("INTERNAL_MESSAGE_SENTINEL")

    monkeypatch.setattr(app_module, "backtest", fail)
    response = client.post("/api/runs", json={"dataset_id": dataset["id"]})
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal research service error."}
    assert "INTERNAL_MESSAGE_SENTINEL" not in response.text + caplog.text
    assert response.headers["cache-control"] == "no-store"
    assert client.app.state.research_slots.acquire(blocking=False)
    client.app.state.research_slots.release()


def test_storage_errors_are_generic_and_recoverable(client, monkeypatch):
    def fail():
        raise sqlite3.OperationalError("PRIVATE_PATH_SENTINEL")

    monkeypatch.setattr(client.app.state.store, "list_datasets", fail)
    response = client.get("/api/datasets")
    assert response.status_code == 503
    assert "PRIVATE_PATH_SENTINEL" not in response.text
    assert response.headers["retry-after"] == "1"


@pytest.mark.parametrize("path", ["/static/../README.md", "/static/%2e%2e/README.md", "/static/%2e%2e%2fREADME.md", "/static/%2e%2e%5cREADME.md", "/static/C:%5cWindows%5cwin.ini"])
def test_static_path_traversal_is_confined(client, path):
    response = client.get(path)
    assert response.status_code == 404
    assert "# SignalForge" not in response.text


def test_sql_injection_and_upload_names_remain_data(client, tmp_path):
    name = "../not-a-real-upload.csv"
    dataset = client.post("/api/datasets", json={"name": name, "csv": csv_text(demo_rows()[:60])}).json()
    assert dataset["name"] == name
    assert not (tmp_path.parent / "not-a-real-upload.csv").exists()
    response = client.post("/api/runs", json={"name": "x'); DROP TABLE datasets; --", "dataset_id": dataset["id"]})
    assert response.status_code == 201
    assert client.get("/api/runs/' OR 1=1 --").status_code == 404
    assert client.delete("/api/runs/' OR 1=1 --").status_code == 404
    assert len(client.get("/api/datasets").json()) == 1


def test_busy_calculations_fail_fast_but_reads_remain_available(client):
    slots = client.app.state.research_slots
    assert slots.acquire(blocking=False)
    assert slots.acquire(blocking=False)
    try:
        response = client.post("/api/runs", json={"dataset_id": "missing"})
        assert response.status_code == 429
        assert response.headers["retry-after"] == "1"
        assert client.post("/api/comparisons", json={"dataset_id": "missing"}).status_code == 429
        assert client.get("/api/health").status_code == 200
    finally:
        slots.release(); slots.release()
    assert client.post("/api/runs", json={"dataset_id": "missing"}).status_code == 404


def test_storage_budgets_preserve_deduplication_and_comparison_atomicity(tmp_path):
    limits = ResourceLimits(max_datasets=1, max_runs=2)
    with TestClient(create_app(tmp_path / "budget.db", limits=limits), base_url="http://127.0.0.1") as client:
        dataset = client.post("/api/datasets/demo").json()
        assert client.post("/api/datasets/demo").json()["id"] == dataset["id"]
        assert client.post("/api/datasets", json={"name": "other", "csv": csv_text(demo_rows()[:60])}).status_code == 409
        assert client.post("/api/comparisons", json={"dataset_id": dataset["id"]}).status_code == 409
        assert client.get("/api/runs").json() == []
        saved = client.post("/api/runs", json={"dataset_id": dataset["id"]}).json()
        assert client.get(f'/api/runs/{saved["id"]}').status_code == 200


def test_byte_budget_is_checked_transactionally_and_deletes_restore_capacity(tmp_path):
    rows = demo_rows()[:60]
    budget = len(json.dumps(rows).encode()) + 4
    store = Store(tmp_path / "bytes.db", ResourceLimits(max_total_bytes=budget))
    store.initialize()
    dataset = store.add_dataset("fixture", rows)
    first = store.add_run("small", dataset["id"], {})
    with pytest.raises(StorageLimitError): store.add_run("large", dataset["id"], {"too": "large"})
    assert store.delete_run(first["id"])
    store.add_run("small again", dataset["id"], {})


def test_concurrent_quota_checks_do_not_overfill_storage(tmp_path):
    store = Store(tmp_path / "concurrent-budget.db", ResourceLimits(max_runs=1))
    store.initialize()
    dataset = store.add_dataset("fixture", demo_rows()[:60])

    def save(i):
        try:
            store.add_run(f"run {i}", dataset["id"], {})
            return "saved"
        except StorageLimitError:
            return "limited"

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(save, range(4)))
    assert outcomes.count("saved") == 1
    assert outcomes.count("limited") == 3


def test_sql_failure_after_first_batch_insert_rolls_back_every_insert(tmp_path):
    store = Store(tmp_path / "rollback.db")
    store.initialize()
    dataset = store.add_dataset("fixture", demo_rows()[:60])
    with pytest.raises(sqlite3.IntegrityError):
        store.add_runs([("first", dataset["id"], {}), ("bad FK", "missing", {})])
    with store.connection() as connection:
        assert connection.execute("SELECT count(*) FROM runs").fetchone()[0] == 0


def test_catalog_queries_do_not_materialize_full_run_or_price_json(tmp_path, monkeypatch):
    store = Store(tmp_path / "summaries.db")
    store.initialize()
    dataset = store.add_dataset("fixture", demo_rows()[:60])
    store.add_run("fixture", dataset["id"], {"metrics": {}, "config": {}, "series": ["LARGE_SERIES_SENTINEL"] * 1000})
    original = json.loads

    def bounded_loads(value):
        assert "LARGE_SERIES_SENTINEL" not in value
        assert len(value) < 50
        return original(value)

    monkeypatch.setattr(json, "loads", bounded_loads)
    assert store.list_runs()[0]["metrics"] == {}
    assert store.list_datasets()[0]["row_count"] == 60


async def body_probe(chunks, headers=(), *, timeout=False, disconnected=False):
    sent, reached = [], []
    iterator = iter(chunks)

    async def receive():
        if timeout: raise TimeoutError()
        if disconnected: return {"type": "http.disconnect"}
        return next(iterator)

    async def send(message): sent.append(message)

    async def endpoint(scope, receive, send):
        reached.append((await receive())["body"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    scope = {"type": "http", "path": "/api/datasets", "method": "POST", "headers": list(headers)}
    await BodyLimitMiddleware(endpoint)(scope, receive, send)
    return sent, reached


def test_declared_oversize_is_rejected_without_reading_body():
    sent, reached = asyncio.run(body_probe([], [(b"content-length", str(MAX_BODY_BYTES + 1).encode())]))
    assert sent[0]["status"] == 413
    assert reached == []


def test_chunked_limit_including_utf8_and_empty_frames():
    chunks = [{"type": "http.request", "body": b"x" * 1_000_000, "more_body": True}, {"type": "http.request", "body": b"", "more_body": True}, {"type": "http.request", "body": b"x" * 1_000_001, "more_body": False}]
    assert asyncio.run(body_probe(chunks))[0][0]["status"] == 413
    valid = '{"text":"é"}'.encode()
    frames = [{"type": "http.request", "body": valid[:10], "more_body": True}, {"type": "http.request", "body": valid[10:], "more_body": False}]
    sent, reached = asyncio.run(body_probe(frames, [(b"content-type", b"application/json")]))
    assert sent[0]["status"] == 200
    assert reached == [valid]


def test_body_timeout_disconnect_mismatched_length_and_ambiguous_framing():
    assert asyncio.run(body_probe([], timeout=True))[0][0]["status"] == 408
    assert asyncio.run(body_probe([], disconnected=True)) == ([], [])
    frames = [{"type": "http.request", "body": b"{}", "more_body": False}]
    assert asyncio.run(body_probe(frames, [(b"content-length", b"1")]))[0][0]["status"] == 400
    assert asyncio.run(body_probe([], [(b"content-length", b"0"), (b"transfer-encoding", b"chunked")]))[0][0]["status"] == 400


@pytest.mark.parametrize("headers", [[(b"content-length", b"-1")], [(b"content-length", b"x")], [(b"content-length", b"0"), (b"content-length", b"0")], [(b"content-type", b"application/json"), (b"content-type", b"text/plain")]])
def test_invalid_or_duplicate_framing_headers_fail_before_body_read(headers):
    sent, reached = asyncio.run(body_probe([], headers))
    assert sent[0]["status"] == 400
    assert reached == []


def test_exact_byte_limit_is_accepted_without_an_off_by_one_rejection():
    content = b'"' + b'x' * (MAX_BODY_BYTES - 2) + b'"'
    frames = [{"type": "http.request", "body": content, "more_body": False}]
    sent, reached = asyncio.run(body_probe(frames, [(b"content-length", str(MAX_BODY_BYTES).encode()), (b"content-type", b"application/json")]))
    assert sent[0]["status"] == 200
    assert reached == [content]


def test_error_responses_keep_security_and_no_store_headers(client):
    responses = [client.get("/api/runs/missing"), client.delete("/api/health"),
                 client.post("/api/runs", json={}),
                 client.post("/api/runs", content="not json", headers={"content-type": "application/json"}),
                 client.post("/api/runs", content="{}", headers={"content-type": "text/plain"}),
                 client.post("/api/runs", content=b'x' * (MAX_BODY_BYTES + 1))]
    assert [r.status_code for r in responses] == [404, 405, 422, 400, 415, 413]
    for response in responses:
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"


def test_existing_records_still_read_when_new_operator_budget_is_lower(tmp_path):
    path = tmp_path / "existing.db"
    with TestClient(create_app(path), base_url="http://127.0.0.1") as client:
        dataset = client.post("/api/datasets/demo").json()
        saved = client.post("/api/runs", json={"dataset_id": dataset["id"]}).json()
    with TestClient(create_app(path, limits=ResourceLimits(max_total_bytes=1)), base_url="http://127.0.0.1") as client:
        assert client.get(f'/api/runs/{saved["id"]}').json() == saved
        assert client.get("/api/runs").json()[0]["id"] == saved["id"]
        assert client.post("/api/runs", json={"dataset_id": dataset["id"]}).status_code == 409
        assert client.delete(f'/api/runs/{saved["id"]}').status_code == 204
