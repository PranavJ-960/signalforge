"""Local workbench HTTP API and static application."""

import csv
import io
import os
import sqlite3
from uuid import uuid4
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from threading import BoundedSemaphore

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .data import demo_rows, parse_csv
from .engine import RunConfig, backtest, warmup_bars
from .store import Store
from .research import STRATEGY_NAMES
from .errors import ResearchInputError, StorageLimitError
from .limits import MAX_BODY_BYTES, ResourceLimits
from .security import BodyLimitMiddleware, LocalSecurityMiddleware

STATIC = Path(__file__).parent / "static"
MAX_BODY = MAX_BODY_BYTES


class NamedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")

    @field_validator("name")
    @classmethod
    def safe_name(cls, value):
        value = value.strip()
        if any(ord(character) < 32 or ord(character) == 127 or 0xD800 <= ord(character) <= 0xDFFF for character in value):
            raise ValueError("Name must not contain control characters or invalid Unicode.")
        return value


class ImportRequest(NamedRequest):
    csv: str = Field(min_length=1, max_length=MAX_BODY)


class RunRequest(NamedRequest):
    name: str = Field(default="Untitled experiment", min_length=1, max_length=80, pattern=r"\S")
    dataset_id: str = Field(min_length=1, max_length=64)
    config: RunConfig = Field(default_factory=RunConfig)


def create_app(db_path: Path | None = None, *, limits: ResourceLimits | None = None) -> FastAPI:
    budgets = limits or ResourceLimits()
    store = Store(db_path or Path(os.getenv("SIGNALFORGE_DB", "data/signalforge.db")), budgets)
    slots = BoundedSemaphore(budgets.max_concurrent_jobs)

    @asynccontextmanager
    async def lifespan(app):
        store.initialize()
        yield

    app = FastAPI(title="SignalForge", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.store = store
    app.state.research_slots = slots
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.add_middleware(LocalSecurityMiddleware)

    @contextmanager
    def research_job(count):
        if not slots.acquire(blocking=False):
            raise HTTPException(429, "Research workers are busy. Retry after the current calculation finishes.", headers={"Retry-After": "1"})
        try:
            store.ensure_capacity(new_runs=count)
            yield
        finally:
            slots.release()

    @app.exception_handler(ResearchInputError)
    async def invalid_input(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(StorageLimitError)
    async def storage_limit(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(sqlite3.DatabaseError)
    async def storage_unavailable(request, exc):
        return JSONResponse({"detail": "Research storage is unavailable or busy."}, status_code=503, headers={"Retry-After": "1"})

    def safe_errors(errors, prefix=()):
        result = []
        for error in errors[:20]:
            loc = list(prefix) + list(error["loc"])
            if error["type"] == "extra_forbidden" and loc:
                loc[-1] = "unknown_field"
            result.append({"loc": loc, "msg": error["msg"], "type": error["type"]})
        return result

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # Echoing raw inputs can break JSON serialization for NaN/Infinity.
        # Keep field-level errors without returning the submitted CSV or values.
        errors = safe_errors(exc.errors())
        return JSONResponse({"detail": errors}, status_code=422)

    @app.exception_handler(ValidationError)
    async def invalid_comparison_config(request, exc):
        return JSONResponse({"detail": safe_errors(exc.errors(), ("body", "config"))}, status_code=422)

    @app.get("/api/health")
    def health():
        with store.connection() as conn:
            conn.execute("SELECT id FROM datasets LIMIT 1")
            conn.execute("SELECT id FROM runs LIMIT 1")
        return {"status": "ok", "version": "1.0.0"}

    @app.get("/api/datasets")
    def datasets():
        return store.list_datasets()

    @app.post("/api/datasets", status_code=201)
    def import_dataset(payload: ImportRequest):
        return store.add_dataset(payload.name.strip(), parse_csv(payload.csv))

    @app.post("/api/datasets/demo", status_code=201)
    def add_demo():
        return store.add_dataset("SYNTH · synthetic daily market", demo_rows())

    @app.get("/api/runs")
    def runs():
        return store.list_runs()

    @app.post("/api/runs", status_code=201)
    def run_experiment(payload: RunRequest):
        with research_job(1):
            dataset = store.dataset(payload.dataset_id)
            if dataset is None:
                raise HTTPException(404, "Dataset not found.")
            result = backtest(dataset["rows"], payload.config)
            attach_dataset(result, dataset, payload.config)
            return store.add_run(payload.name, payload.dataset_id, result)

    def attach_dataset(result, dataset, config):
        metadata = {key: value for key, value in dataset.items() if key != "rows"} | {"symbol": config.symbol}
        result["dataset"] = metadata
        result["research"]["dataset"] = metadata

    @app.post("/api/comparisons", status_code=201)
    def compare_strategies(payload: RunRequest):
        with research_job(3):
            return calculate_comparison(payload)

    def calculate_comparison(payload):
        dataset = store.dataset(payload.dataset_id)
        if dataset is None:
            raise HTTPException(404, "Dataset not found.")
        configs = [RunConfig.model_validate(payload.config.model_dump() | {"strategy": strategy}) for strategy in STRATEGY_NAMES]
        begin = max(warmup_bars(c) + 1 for c in configs)
        group_id, entries = uuid4().hex, []
        for config in configs:
            result = backtest(dataset["rows"], config, evaluation_start_index=begin)
            attach_dataset(result, dataset, config)
            result["research"]["comparison_id"] = group_id
            entries.append((f"{payload.name.strip()[:45]} · {config.strategy}", dataset["id"], result))
        saved = store.add_runs(entries)
        return {"id": group_id, "evaluation_start": saved[0]["research"]["metrics"]["start"],
                "evaluation_end": saved[0]["research"]["metrics"]["end"],
                "rows": [{"run_id": run["id"], "strategy": run["config"]["strategy"],
                          "metrics": run["research"]["metrics"], "out_of_sample": run["research"]["out_of_sample"],
                          "warnings": run["research"]["warnings"]} for run in saved]}

    def find_run(run_id):
        result = store.run(run_id)
        if result is None:
            raise HTTPException(404, "Experiment not found.")
        return result

    @app.get("/api/runs/{run_id}")
    def run_detail(run_id: str):
        return find_run(run_id)

    @app.delete("/api/runs/{run_id}", status_code=204)
    def delete_run(run_id: str):
        if not store.delete_run(run_id):
            raise HTTPException(404, "Experiment not found.")
        return Response(status_code=204)

    @app.get("/api/runs/{run_id}/export")
    def export_run(run_id: str):
        result = find_run(run_id)
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=["date", "equity", "benchmark", "drawdown", "signal", "position", "return", "transaction_cost"])
        writer.writeheader()
        writer.writerows(result["series"])
        return Response(output.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="signalforge-{result["id"]}.csv"'})

    @app.get("/api/runs/{run_id}/report")
    def export_report(run_id: str):
        result = find_run(run_id)
        return JSONResponse(result, headers={"Content-Disposition": f'attachment; filename="signalforge-{result["id"]}-report.json"'})

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/docs", include_in_schema=False)
    def docs():
        return FileResponse(STATIC / "api.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


app = create_app()
