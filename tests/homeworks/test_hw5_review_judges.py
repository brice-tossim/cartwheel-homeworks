"""Tests for the review page's Judge tab data (analysis/review_app/judges.py).

Each registered judge is compared with the human labels on the dev split
only: the counts, the two rates, and every turn where the two verdicts
differ, with the judge's critique. A reviewer then records who was right on
each disagreement, with a reason; the last review of a turn wins.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from analysis.review_app import judges

MODE = "misses_store_orders"
JUDGE = f"{MODE}-v0"
HASH = "abc123"

# Human labels use Pass = 1. p* are Pass turns, f* are Fail turns.
LABELS = {"p0": 1, "p1": 1, "p2": 1, "f0": 0, "f1": 0, "t0": 1}
# The judge's verdicts, Pass = 1: wrong on p2 (too strict) and f1 (missed it).
PREDICTIONS = {"p0": 1, "p1": 1, "p2": 0, "f0": 0, "f1": 1, "t0": 0}


@pytest.fixture
def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "state"
    monkeypatch.setenv("CARTWHEEL_ANALYSIS_STATE", str(root))
    (root / "hw5_labels").mkdir(parents=True)
    (root / "judges").mkdir()
    rows = [{"trace_id": tid, "label": label, "source": "human"} for tid, label in LABELS.items()]
    (root / "hw5_labels" / f"{MODE}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    splits = {MODE: {"train": [], "dev": ["p0", "p1", "p2", "f0", "f1"], "test": ["t0"]}}
    (root / "splits.json").write_text(json.dumps(splits))
    judge = {
        "judge_id": JUDGE,
        "mode": MODE,
        "version": 0,
        "model": "gpt-4o-mini-2024-07-18",
        "prompt_hash": HASH,
        "label_convention": "pass_positive",
        "predictions": {HASH: PREDICTIONS},
        "critiques": {HASH: {"p2": "The agent asked for the order id.", "f1": "The agent used the orders."}},
    }
    (root / "judges" / f"{JUDGE}.json").write_text(json.dumps(judge))
    (root / "judges" / f"_history_{MODE}.json").write_text(json.dumps({"versions": [{"judge_id": JUDGE}]}))
    return root


def _only_judge() -> judges.JudgeSummary:
    [summary] = judges.list_judges()
    return summary


def test_each_judge_is_scored_on_the_dev_split(state: Path) -> None:
    summary = _only_judge()

    assert summary["judge_id"] == JUDGE
    assert summary["mode"] == MODE
    assert summary["model"] == "gpt-4o-mini-2024-07-18"
    assert summary["split"] == "dev"
    assert (summary["tp"], summary["fn"], summary["tn"], summary["fp"]) == (2, 1, 1, 1)
    assert summary["n"] == 5
    assert summary["tpr"] == pytest.approx(2 / 3, abs=1e-4)
    assert summary["tnr"] == 0.5
    assert len(summary["tpr_interval"]) == 2


def test_disagreements_carry_both_verdicts_and_the_critique(state: Path) -> None:
    disagreements = _only_judge()["disagreements"]

    assert disagreements == [
        {"trace_id": "p2", "human": "Pass", "judge": "Fail", "critique": "The agent asked for the order id."},
        {"trace_id": "f1", "human": "Fail", "judge": "Pass", "critique": "The agent used the orders."},
    ]


def test_test_split_verdicts_never_appear(state: Path) -> None:
    traces = [d["trace_id"] for d in _only_judge()["disagreements"]]

    assert "t0" not in traces


def test_the_history_files_are_not_judges(state: Path) -> None:
    assert [s["judge_id"] for s in judges.list_judges()] == [JUDGE]


def test_a_judge_without_dev_verdicts_is_left_out(state: Path) -> None:
    other = {"judge_id": f"{MODE}-v1", "mode": MODE, "prompt_hash": "new", "predictions": {}, "model": "m"}
    (state / "judges" / f"{MODE}-v1.json").write_text(json.dumps(other))

    assert [s["judge_id"] for s in judges.list_judges()] == [JUDGE]


def test_a_review_is_saved_and_listed(state: Path) -> None:
    judges.save_review(JUDGE, "f1", "judge_wrong", "Order 6182 is from store 4.")

    [review] = judges.list_reviews()
    assert review["judge_id"] == JUDGE
    assert review["trace_id"] == "f1"
    assert review["verdict"] == "judge_wrong"
    assert review["why"] == "Order 6182 is from store 4."


def test_the_last_review_of_a_turn_wins(state: Path) -> None:
    judges.save_review(JUDGE, "f1", "judge_wrong", "First thought.")
    judges.save_review(JUDGE, "f1", "label_wrong", "On a second look the agent was right.")

    [review] = judges.list_reviews()
    assert review["verdict"] == "label_wrong"
    lines = (state / "judge_reviews" / f"{JUDGE}.jsonl").read_text().splitlines()
    assert len(lines) == 2


def test_a_review_needs_a_known_verdict(state: Path) -> None:
    with pytest.raises(judges.BadReview):
        judges.save_review(JUDGE, "f1", "maybe", "Unsure.")


def test_only_a_disagreement_can_be_reviewed(state: Path) -> None:
    with pytest.raises(judges.BadReview):
        judges.save_review(JUDGE, "p0", "judge_wrong", "They agreed.")


def test_a_review_of_an_unknown_judge_is_refused(state: Path) -> None:
    with pytest.raises(judges.UnknownJudge):
        judges.save_review("nope-v0", "f1", "judge_wrong", "No such judge.")
