"""Strict, deterministic daily close data ingestion."""

import csv
import hashlib
import io
import json
import math
import random
from datetime import date, timedelta

from .errors import ResearchInputError
from .limits import MAX_BODY_BYTES, MAX_CSV_FIELD_CHARS

MAX_ROWS = 10_000


def validate_rows(rows: list[dict]) -> list[dict]:
    if not 60 <= len(rows) <= MAX_ROWS:
        raise ResearchInputError(f"Supply between 60 and {MAX_ROWS:,} daily observations.")
    clean = []
    previous = None
    for index, row in enumerate(rows, start=1):
        try:
            day = date.fromisoformat(str(row["date"]))
            if day.isoformat() != str(row["date"]):
                raise ResearchInputError("Non-canonical date")
            if isinstance(row["close"], bool):
                raise ResearchInputError("Boolean prices are not valid observations.")
            close = float(row["close"])
        except (KeyError, ValueError, TypeError, OverflowError) as exc:
            raise ResearchInputError(f"Row {index}: expected an ISO date and numeric close.") from exc
        if not math.isfinite(close) or not 1e-8 <= close <= 1e12:
            raise ResearchInputError(f"Row {index}: close must be finite and between 1e-8 and 1e12.")
        if previous is not None and day <= previous:
            raise ResearchInputError(f"Row {index}: dates must be unique and strictly increasing.")
        previous = day
        clean.append({"date": day.isoformat(), "close": close})
    return clean


def parse_csv(content: str) -> list[dict]:
    try:
        if len(content) > MAX_BODY_BYTES or len(content.encode("utf-8")) > MAX_BODY_BYTES:
            raise ResearchInputError("CSV exceeds the 2 MB parser limit.")
    except UnicodeEncodeError as exc:
        raise ResearchInputError("CSV must contain valid UTF-8 text.") from exc
    if "\x00" in content:
        raise ResearchInputError("CSV must not contain NUL characters.")
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")), strict=True)
    rows = []
    try:
        if not reader.fieldnames or not {"date", "close"} <= set(reader.fieldnames):
            raise ResearchInputError("CSV must contain date and close columns (case sensitive).")
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ResearchInputError("CSV contains duplicate column names.")
        if len(reader.fieldnames) > 32 or any(not name or len(name) > 64 for name in reader.fieldnames):
            raise ResearchInputError("CSV supports at most 32 nonempty column names of at most 64 characters.")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ResearchInputError(f"Row {len(rows) + 1}: CSV field count must match its header.")
            if any(len(value) > MAX_CSV_FIELD_CHARS for value in row.values()):
                raise ResearchInputError("Malformed CSV or a field exceeds the 128 Ki-character limit.")
            rows.append(row)
            if len(rows) > MAX_ROWS:
                raise ResearchInputError(f"CSV exceeds {MAX_ROWS:,} rows.")
    except csv.Error as exc:
        raise ResearchInputError("Malformed CSV or a field exceeds the 128 KB limit.") from exc
    return validate_rows(rows)


def fingerprint(rows: list[dict]) -> str:
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def demo_rows() -> list[dict]:
    rng = random.Random(42)
    rows, day, price = [], date(2021, 1, 1), 100.0
    while len(rows) < 1000:
        if day.weekday() < 5:
            regime = 0.0007 if len(rows) < 350 else (-0.0004 if len(rows) < 600 else 0.0005)
            price *= math.exp(regime + rng.gauss(0, 0.012))
            rows.append({"date": day.isoformat(), "close": round(price, 6)})
        day += timedelta(days=1)
    return rows
