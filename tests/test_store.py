import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from signalforge.data import demo_rows
from signalforge.store import Store


def test_concurrent_imports_are_deduplicated(tmp_path):
    store = Store(tmp_path / "concurrent.db")
    store.initialize()
    rows = demo_rows()
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(lambda i: store.add_dataset(f"Import {i}", rows), range(8)))
    assert len({record["id"] for record in records}) == 1
    assert len(store.list_datasets()) == 1
    assert store.dataset(records[0]["id"])["rows"] == rows


def test_newer_schema_is_not_downgraded(tmp_path):
    path = tmp_path / "future.db"
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA user_version=99")
    with pytest.raises(RuntimeError, match="newer"):
        Store(path).initialize()
