"""Tests for exporting one mode's HW4 labels to the HW5 convention.

HW4 stores 1 when the failure is present. HW5 wants 1 for Pass (failure
absent) and 0 for Fail, in analysis/state/hw5_labels/<mode>.jsonl, with the
evidence behind each label. The HW4 file must stay untouched.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from analysis import run_judges

MODE = "misses_store_orders"
FAILED = "aaaa"
PASSED = "bbbb"
FLIPPED = "cccc"


def _write_jsonl(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


@pytest.fixture
def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "state"
    monkeypatch.setenv("CARTWHEEL_ANALYSIS_STATE", str(root))
    _write_jsonl(
        root / "labels" / f"{MODE}.jsonl",
        [
            {"trace_id": FAILED, "label": 1, "source": "human", "label_id": f"{FAILED}#0"},
            {"trace_id": PASSED, "label": 0, "source": "human", "label_id": f"{PASSED}#0"},
            {"trace_id": FLIPPED, "label": 0, "source": "human", "label_id": f"{FLIPPED}#0"},
            {"trace_id": FLIPPED, "label": 1, "source": "human", "label_id": f"{FLIPPED}#1"},
        ],
    )
    notes = [
        {"id": "n1", "trace_id": FAILED, "kind": "note", "quote": "Harbor Knits",
         "note": "searched the store as a product", "removed_ts": None},
        {"id": "n2", "trace_id": FAILED, "kind": "note", "quote": None,
         "note": "unrelated tone issue", "removed_ts": None},
        {"id": "n3", "trace_id": FAILED, "kind": "note", "quote": None,
         "note": "removed note", "removed_ts": "2026-11-01T00:00:00+00:00"},
        {"id": "n4", "trace_id": FLIPPED, "kind": "note", "quote": None,
         "note": "ignored the store in the results", "removed_ts": None},
    ]
    (root / "annotations.json").write_text(json.dumps({"annotations": notes}))
    patterns = {"modes": [{"name": MODE, "note_ids": ["n1", "n3", "n4"]},
                          {"name": "too_much_detail", "note_ids": ["n2"]}]}
    (root / "patterns.json").write_text(json.dumps(patterns))
    return root


def _exported(root: Path) -> dict[str, dict[str, object]]:
    lines = (root / "hw5_labels" / f"{MODE}.jsonl").read_text().splitlines()
    rows = [json.loads(line) for line in lines]
    return {str(row["trace_id"]): row for row in rows}


def test_export_flips_to_pass_is_one(state: Path) -> None:
    run_judges.export_labels(MODE)

    rows = _exported(state)
    assert {tid: row["label"] for tid, row in rows.items()} == {
        FAILED: 0,
        PASSED: 1,
        FLIPPED: 0,
    }


def test_export_keeps_one_live_label_per_trace(state: Path) -> None:
    run_judges.export_labels(MODE)

    lines = (state / "hw5_labels" / f"{MODE}.jsonl").read_text().splitlines()
    assert len(lines) == 3
    assert _exported(state)[FLIPPED]["label_id"] == f"{FLIPPED}#1"


def test_export_attaches_the_mode_notes_as_evidence(state: Path) -> None:
    run_judges.export_labels(MODE)

    rows = _exported(state)
    assert rows[FAILED]["evidence"] == [
        {"note_id": "n1", "quote": "Harbor Knits", "note": "searched the store as a product"}
    ]
    assert rows[FLIPPED]["evidence"] == [
        {"note_id": "n4", "quote": None, "note": "ignored the store in the results"}
    ]
    assert rows[PASSED]["evidence"] == []


def test_export_leaves_the_hw4_labels_untouched(state: Path) -> None:
    hw4 = state / "labels" / f"{MODE}.jsonl"
    before = hw4.read_text()

    run_judges.export_labels(MODE)

    assert hw4.read_text() == before


def test_export_returns_the_class_counts(state: Path) -> None:
    assert run_judges.export_labels(MODE) == {"pass": 1, "fail": 2}


def test_command_line_runs_the_export(state: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_judges.main(["export_labels", MODE])

    assert set(_exported(state)) == {FAILED, PASSED, FLIPPED}
    assert json.loads(capsys.readouterr().out) == {"pass": 1, "fail": 2}
