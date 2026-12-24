"""Transactional SQLite persistence; each operation owns its connection."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .data import fingerprint
from .errors import StorageLimitError
from .limits import ResourceLimits


class Store:
    def __init__(self, path: Path, limits: ResourceLimits | None = None):
        self.path = path
        self.limits = limits or ResourceLimits()

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            with conn:
                yield conn

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            if conn.execute("PRAGMA user_version").fetchone()[0] > 1:
                raise RuntimeError("Database schema is newer than this SignalForge version.")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS datasets (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
                    fingerprint TEXT NOT NULL UNIQUE, rows_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
                    dataset_id TEXT NOT NULL REFERENCES datasets(id), result_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS runs_created ON runs(created_at DESC);
                PRAGMA user_version=1;
            """)

    def add_dataset(self, name: str, rows: list[dict]) -> dict:
        digest = fingerprint(rows)
        encoded = json.dumps(rows)
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            record = conn.execute("SELECT * FROM datasets WHERE fingerprint=?", (digest,)).fetchone()
            if record is not None:
                return self.dataset_summary(record)
            count = conn.execute("SELECT count(*) FROM datasets").fetchone()[0]
            if count >= self.limits.max_datasets:
                raise StorageLimitError("Dataset budget reached. Archive this workspace or use another local database.")
            self._check_capacity(conn, extra_bytes=len(encoded.encode("utf-8")))
            conn.execute("INSERT INTO datasets VALUES (?, ?, ?, ?, ?)",
                         (uuid4().hex, name, datetime.now(timezone.utc).isoformat(), digest, encoded))
            record = conn.execute("SELECT * FROM datasets WHERE fingerprint=?", (digest,)).fetchone()
        return self.dataset_summary(record)

    @staticmethod
    def dataset_summary(record) -> dict:
        rows = json.loads(record["rows_json"])
        return {key: record[key] for key in ("id", "name", "created_at", "fingerprint")} | {
            "row_count": len(rows), "start": rows[0]["date"], "end": rows[-1]["date"]
        }

    def list_datasets(self) -> list[dict]:
        with self.connection() as conn:
            return [dict(row) for row in conn.execute("""
                SELECT id, name, created_at, fingerprint,
                    json_array_length(rows_json) AS row_count,
                    json_extract(rows_json, '$[0].date') AS start,
                    json_extract(rows_json, '$[#-1].date') AS end
                FROM datasets ORDER BY created_at DESC
            """)]

    def _check_capacity(self, conn, new_runs=0, extra_bytes=0):
        count, used = conn.execute("""
            SELECT (SELECT count(*) FROM runs),
                coalesce((SELECT sum(length(CAST(rows_json AS BLOB))) FROM datasets), 0) +
                coalesce((SELECT sum(length(CAST(result_json AS BLOB))) FROM runs), 0)
        """).fetchone()
        if count + new_runs > self.limits.max_runs:
            raise StorageLimitError("Saved experiment budget reached. Delete unneeded results or archive the workspace.")
        if used + extra_bytes > self.limits.max_total_bytes:
            raise StorageLimitError("Stored JSON byte budget reached. Delete unneeded results or archive the workspace.")

    def ensure_capacity(self, new_runs=0):
        with self.connection() as conn:
            self._check_capacity(conn, new_runs=new_runs)

    def dataset(self, dataset_id: str):
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM datasets WHERE id=?", (dataset_id,)).fetchone()
        if row is None:
            return None
        return self.dataset_summary(row) | {"rows": json.loads(row["rows_json"])}

    def add_run(self, name: str, dataset_id: str, result: dict) -> dict:
        return self.add_runs([(name, dataset_id, result)])[0]

    def add_runs(self, entries: list[tuple[str, str, dict]]) -> list[dict]:
        """Persist a comparison atomically, after all strategies have computed."""
        saved = []
        encoded = [json.dumps(result, allow_nan=False) for _, _, result in entries]
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._check_capacity(conn, new_runs=len(entries), extra_bytes=sum(len(value.encode("utf-8")) for value in encoded))
            for (name, dataset_id, result), serialized in zip(entries, encoded, strict=True):
                run = {"id": uuid4().hex, "name": name, "created_at": datetime.now(timezone.utc).isoformat(), "dataset_id": dataset_id}
                conn.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?)", (*run.values(), serialized))
                saved.append(run | result)
        return saved

    def list_runs(self) -> list[dict]:
        with self.connection() as conn:
            rows = conn.execute("""
                SELECT id, name, created_at, dataset_id,
                    json_extract(result_json, '$.metrics') AS metrics_json,
                    json_extract(result_json, '$.config') AS config_json,
                    json_extract(result_json, '$.research.dataset') AS dataset_json,
                    json_extract(result_json, '$.research.strategy_name') AS strategy_name,
                    json_extract(result_json, '$.research.metrics') AS research_metrics_json,
                    json_extract(result_json, '$.research.out_of_sample.metrics') AS test_metrics_json,
                    json_extract(result_json, '$.research.out_of_sample.status') AS test_status,
                    json_extract(result_json, '$.research.warnings') AS warnings_json,
                    json_extract(result_json, '$.research.comparison_id') AS comparison_id
                FROM runs ORDER BY created_at DESC LIMIT 100
            """).fetchall()
        result = []
        for row in rows:
            summary = {key: row[key] for key in ("id", "name", "created_at", "dataset_id")} | {
                "metrics": json.loads(row["metrics_json"]), "config": json.loads(row["config_json"])
            }
            if row["research_metrics_json"] is not None:
                summary["research"] = {
                    "dataset": json.loads(row["dataset_json"]), "strategy_name": row["strategy_name"],
                    "metrics": json.loads(row["research_metrics_json"]), "warnings": json.loads(row["warnings_json"]),
                    "comparison_id": row["comparison_id"],
                    "out_of_sample": {"status": row["test_status"], "metrics": json.loads(row["test_metrics_json"]) if row["test_metrics_json"] else None},
                }
            result.append(summary)
        return result

    def run(self, run_id: str):
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            return None
        return {key: row[key] for key in ("id", "name", "created_at", "dataset_id")} | json.loads(row["result_json"])

    def delete_run(self, run_id: str) -> bool:
        with self.connection() as conn:
            return conn.execute("DELETE FROM runs WHERE id=?", (run_id,)).rowcount > 0
