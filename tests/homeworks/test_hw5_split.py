"""Tests for splitting one mode's HW5 labels (analysis/state/splits.json).

The split covers only turns with a saved judge input, uses 20/40/40, and is
made once: a second call returns the saved split instead of reshuffling.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from analysis import run_judges

MODE = "misses_store_orders"


@pytest.fixture
def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "state"
    monkeypatch.setenv("CARTWHEEL_ANALYSIS_STATE", str(root))
    labels = root / "hw5_labels" / f"{MODE}.jsonl"
    labels.parent.mkdir(parents=True)
    rows = [{"trace_id": f"p{i}", "label": 1} for i in range(30)]
    rows += [{"trace_id": f"f{i}", "label": 0} for i in range(30)]
    rows += [{"trace_id": "no-input", "label": 0}]
    labels.write_text("".join(json.dumps(row) + "\n" for row in rows))
    inputs = [{"trace_id": row["trace_id"], "trace": []} for row in rows[:-1]]
    (root / "hw5_trace_inputs.json").write_text(json.dumps(inputs))
    other = {"other_mode": {"train": ["x"], "dev": [], "test": []}}
    (root / "splits.json").write_text(json.dumps(other))
    return root


def test_split_covers_only_turns_with_an_input(state: Path) -> None:
    splits = run_judges.split_data(MODE)

    every = splits["train"] + splits["dev"] + splits["test"]
    assert len(every) == 60
    assert "no-input" not in every


def test_split_is_20_40_40_per_class(state: Path) -> None:
    splits = run_judges.split_data(MODE)

    fails = {name: sum(tid.startswith("f") for tid in ids) for name, ids in splits.items()}
    assert fails == {"train": 6, "dev": 12, "test": 12}


def test_second_call_returns_the_saved_split(state: Path) -> None:
    first = run_judges.split_data(MODE)
    saved = (state / "splits.json").read_text()

    again = run_judges.split_data(MODE, seed=99)

    assert again == first
    assert (state / "splits.json").read_text() == saved


def test_other_modes_splits_are_kept(state: Path) -> None:
    run_judges.split_data(MODE)

    saved = json.loads((state / "splits.json").read_text())
    assert saved["other_mode"]["train"] == ["x"]
