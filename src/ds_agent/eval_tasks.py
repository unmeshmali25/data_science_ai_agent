"""Typed loader and schema for per-file Olist evaluation tasks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from ds_agent.config import EVAL_TASKS_DIR

EvalCategory = Literal[
    "descriptive_eda",
    "join_and_hygiene_trap",
    "statistical_inference",
    "predictive_modeling",
    "abstention_and_sanity",
]


class DeterministicCheck(BaseModel):
    """A programmatic numeric/boolean assertion for grading agent output."""

    name: str
    expected: int | float | str | bool
    kind: Literal["exact_int", "float_tol", "exact_str", "bool"] = "float_tol"
    tolerance: float = 0.0
    unit: str | None = None


class EvalTask(BaseModel):
    """Single verified evaluation task stored under data/eval_tasks/<category>/."""

    id: str = Field(pattern=r"^t\d{2}$")
    category: EvalCategory
    title: str
    question: str
    tables_used: list[str]
    ground_truth: dict[str, Any]
    deterministic_checks: list[DeterministicCheck]
    expected_points: list[str]
    traps_and_edge_cases: list[str] = Field(default_factory=list)
    reference_sql: str | None = None


def discover_eval_task_files(tasks_dir: Path = EVAL_TASKS_DIR) -> list[Path]:
    """Return sorted task JSON paths under data/eval_tasks/."""
    if not tasks_dir.exists():
        return []
    return sorted(tasks_dir.glob("*/*.json"))


def load_eval_tasks(
    tasks_dir: Path = EVAL_TASKS_DIR,
    *,
    category: EvalCategory | None = None,
) -> list[EvalTask]:
    """Load, validate, and sort evaluation tasks by task ID."""
    tasks: list[EvalTask] = []
    seen_ids: set[str] = set()

    for path in discover_eval_task_files(tasks_dir):
        raw = json.loads(path.read_text(encoding="utf-8"))
        task = EvalTask.model_validate(raw)
        if path.parent.name != task.category:
            raise ValueError(
                f"Task {task.id} category '{task.category}' does not match "
                f"parent folder '{path.parent.name}' ({path})"
            )
        if task.id in seen_ids:
            raise ValueError(f"Duplicate eval task id '{task.id}' found at {path}")
        seen_ids.add(task.id)
        if category is None or task.category == category:
            tasks.append(task)

    return sorted(tasks, key=lambda t: t.id)
