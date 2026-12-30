"""Schema and live ground-truth verification tests for data/eval_tasks/."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from ds_agent.config import DATA_RAW_DIR
from ds_agent.eval_tasks import load_eval_tasks


def test_eval_tasks_schema_and_uniqueness() -> None:
    tasks = load_eval_tasks()
    assert len(tasks) >= 1
    ids = [t.id for t in tasks]
    assert len(ids) == len(set(ids))
    for task in tasks:
        assert task.question.strip()
        assert task.tables_used
        assert task.expected_points
        assert task.deterministic_checks


def test_load_eval_tasks_rejects_mismatched_folder_category(tmp_path: Path) -> None:
    bad_dir = tmp_path / "statistical_inference"
    bad_dir.mkdir(parents=True)
    payload = {
        "id": "t99",
        "category": "descriptive_eda",
        "title": "Mismatch",
        "question": "Q?",
        "tables_used": ["olist_orders_dataset.csv"],
        "ground_truth": {"x": 1},
        "deterministic_checks": [{"name": "x", "expected": 1, "kind": "exact_int"}],
        "expected_points": ["Point"],
    }
    (bad_dir / "t99_bad.json").write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="does not match parent folder"):
        load_eval_tasks(tmp_path)


def test_eval_tasks_reference_sql_matches_ground_truth() -> None:
    if not (DATA_RAW_DIR / "olist_orders_dataset.csv").exists():
        pytest.skip("Olist CSVs not downloaded locally in data/raw/")

    tasks = load_eval_tasks()
    con = duckdb.connect()

    for task in tasks:
        if not task.reference_sql:
            continue
        sql = task.reference_sql.format(data_raw_dir=DATA_RAW_DIR.as_posix())
        cur = con.execute(sql)
        cols = [desc[0] for desc in cur.description]
        rows = cur.fetchall()
        assert len(rows) == 1, f"{task.id} reference_sql returned {len(rows)} rows"
        actual = dict(zip(cols, rows[0], strict=True))

        for key, expected in task.ground_truth.items():
            assert key in actual, f"{task.id} missing column '{key}' in reference_sql output"
            if isinstance(expected, float):
                assert actual[key] == pytest.approx(expected, abs=1e-4), (
                    f"{task.id}.{key}: got {actual[key]}, expected {expected}"
                )
            else:
                assert actual[key] == expected, (
                    f"{task.id}.{key}: got {actual[key]}, expected {expected}"
                )
