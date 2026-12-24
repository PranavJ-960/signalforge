"""Portfolio evidence must come from saved API output, with safe regeneration."""

import csv
import io
import json
import sqlite3
from contextlib import closing

import pytest

from scripts.build_results import build, number, render


@pytest.fixture(scope="module")
def evidence(tmp_path_factory):
    output = tmp_path_factory.mktemp("evidence") / "new-output"
    summary = build(output)
    return output, summary


def test_generated_evidence_matches_saved_database_and_all_export_values(evidence):
    output, summary = evidence
    with closing(sqlite3.connect(output / "experiments.db")) as connection:
        assert connection.execute("SELECT count(*) FROM datasets").fetchone()[0] == 1
        records = dict(connection.execute("SELECT id, result_json FROM runs"))
    assert len(records) == len(summary["runs"]) == 10
    for run in summary["runs"]:
        stem = f"{run['scenario']}-{run['strategy']}"
        saved = json.loads(records[run["run_id"]])
        exported = json.loads((output / f"{stem}.json").read_text(encoding="utf-8"))
        assert exported["research"] == saved["research"]
        assert run["metrics"] == saved["research"]["metrics"]
        assert run["out_of_sample"] == saved["research"]["out_of_sample"]
        assert run["config"] == saved["config"]
        assert saved["dataset"]["fingerprint"] == summary["dataset"]["fingerprint"]
        rows = list(csv.DictReader(io.StringIO((output / f"{stem}.csv").read_text(encoding="utf-8"))))
        assert len(rows) == len(saved["series"]) == 1000
        for row, actual in zip(rows, saved["series"], strict=True):
            assert row["date"] == actual["date"]
            for key in row.keys() - {"date"}:
                assert float(row[key]) == actual[key]


def test_cost_scenarios_are_matched_and_predeclared(evidence):
    _, summary = evidence
    compared = [r for r in summary["runs"] if r["scenario"] != "sized_risk_demo"]
    assert len({(r["metrics"]["start"], r["metrics"]["end"]) for r in compared}) == 1
    for strategy in ("momentum", "mean_reversion", "ridge"):
        runs = {r["scenario"]: r for r in compared if r["strategy"] == strategy}
        assert runs["zero_cost"]["metrics"]["total_transaction_costs"] == 0
        assert runs["zero_cost"]["metrics"]["total_return"] >= runs["baseline_10bps"]["metrics"]["total_return"] >= runs["stress_50bps"]["metrics"]["total_return"]
        assert all(r["config"]["random_seed"] == 42 for r in runs.values())


def test_markdown_uses_research_period_values_and_retains_caveats(evidence):
    output, summary = evidence
    markdown = render(summary)
    assert (output / "RESULTS.md").read_text(encoding="utf-8") == markdown
    for run in (r for r in summary["runs"] if r["scenario"] == "baseline_10bps"):
        assert f"| {run['strategy']} | {number(run['metrics']['total_return'], percent=True)} |" in markdown
        assert number(run["out_of_sample"]["metrics"]["total_return"], percent=True) in markdown
    assert "Synthetic integration evidence only" in markdown
    assert "not cryptocurrency-market results" in markdown
    assert "chronological_prequential" in markdown
    assert "not probabilities of future profit" in markdown


def test_regeneration_refuses_existing_output_without_touching_it(tmp_path):
    output = tmp_path / "existing"
    output.mkdir()
    sentinel = output / "experiments.db"
    sentinel.write_bytes(b"existing research must survive")
    with pytest.raises(FileExistsError):
        build(output)
    assert sentinel.read_bytes() == b"existing research must survive"
    assert list(output.iterdir()) == [sentinel]
