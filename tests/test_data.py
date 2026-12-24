import csv
import io

import pytest

from signalforge.data import demo_rows, fingerprint, parse_csv, validate_rows


def to_csv(rows):
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=["date", "close"])
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def test_demo_is_deterministic_and_round_trips():
    rows = demo_rows()
    assert rows == demo_rows()
    assert len(rows) == 1000
    assert parse_csv("\ufeff" + to_csv(rows)) == rows
    assert fingerprint(rows) == fingerprint(parse_csv(to_csv(rows)))


@pytest.mark.parametrize("close", ["NaN", "inf", "-inf", "0", "-1", "abc", "1e100", "1e-20"])
def test_rejects_bad_prices(close):
    rows = demo_rows()[:60]
    rows[10]["close"] = close
    with pytest.raises(ValueError, match="Row 11"):
        validate_rows(rows)


def test_rejects_duplicate_unsorted_and_invalid_dates():
    for date_value in ["2021-01-01", "2020-12-31", "2021-02-30", "yesterday", "20210104", "2021-W01-1"]:
        rows = demo_rows()[:60]
        rows[1]["date"] = date_value
        with pytest.raises(ValueError, match="Row 2"):
            validate_rows(rows)


def test_rejects_schema_and_length():
    with pytest.raises(ValueError, match="columns"):
        parse_csv("Date,Close\n2020-01-01,100")
    with pytest.raises(ValueError, match="60"):
        validate_rows(demo_rows()[:59])
    with pytest.raises(ValueError, match="exceeds"):
        parse_csv("date,close\n" + "2020-01-01,100\n" * 10001)


@pytest.mark.parametrize("content", ['date,close\n2024-01-01,"100', 'date,close\n2024-01-01,' + '1' * 140_000, 'x' * 140_000], ids=["unclosed-quote", "oversize-field", "oversize-header"])
def test_malformed_csv_returns_a_validation_error(content):
    with pytest.raises(ValueError, match="Malformed CSV"):
        parse_csv(content)


def test_duplicate_csv_headers_are_rejected():
    with pytest.raises(ValueError, match="duplicate column"):
        parse_csv("date,close,close\n2024-01-01,100,200")
