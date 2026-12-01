"""Tests for freezing the chosen judge and measuring it once on the test split.

The judge is frozen, run on the test traces with the saved judge inputs, and
its metrics are saved to analysis/report/test-<judge_id>.json. A run that
stops partway resumes without freezing again.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from analysis import run_judges
from analysis.helpers import register_judge

MODE = "misses_store_orders"
JUDGE_ID = f"{MODE}-v0"
PASSES = [f"p{i}" for i in range(4)]
FAILS = [f"f{i}" for i in range(4)]


@pytest.fixture
def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "state"
    monkeypatch.setenv("CARTWHEEL_ANALYSIS_STATE", str(root))
    monkeypatch.delenv("CARTWHEEL_JUDGE_TRACE_SOURCE", raising=False)
    labels = root / "hw5_labels" / f"{MODE}.jsonl"
    labels.parent.mkdir(parents=True)
    rows = [{"trace_id": t, "label": 1} for t in PASSES] + [{"trace_id": t, "label": 0} for t in FAILS]
    labels.write_text("".join(json.dumps(row) + "\n" for row in rows))
    splits = {MODE: {"train": [], "dev": [], "test": sorted(PASSES + FAILS)}}
    (root / "splits.json").write_text(json.dumps(splits))
    register_judge(mode=MODE, prompt_text="Judge the store's orders.", judge_model=run_judges.JUDGE_MODEL)
    return root


def _one_missed_failure(prompt_text: str, batch: list[str]) -> dict[str, int]:
    # Right on every turn except f0, which it calls Pass.
    return {tid: 1 if tid.startswith("p") or tid == "f0" else 0 for tid in batch}


def _failing(prompt_text: str, batch: list[str]) -> dict[str, int]:
    raise ValueError("the judge returned an invalid verdict")


def _judge(state: Path) -> dict[str, object]:
    return json.loads((state / "judges" / f"{JUDGE_ID}.json").read_text())


def test_test_run_freezes_the_judge(state: Path) -> None:
    run_judges.run_test(JUDGE_ID, classify=_one_missed_failure)

    assert _judge(state)["status"] == "frozen"


def test_test_run_saves_the_metrics_and_class_counts(state: Path) -> None:
    result = run_judges.run_test(JUDGE_ID, classify=_one_missed_failure)

    saved = json.loads((state.parent / "report" / f"test-{JUDGE_ID}.json").read_text())
    assert saved["judge_id"] == JUDGE_ID
    assert saved["split"] == "test"
    assert saved["tpr"] == 1.0
    assert saved["tnr"] == 0.75
    assert saved["pass"] == 4
    assert saved["fail"] == 4
    assert saved["disagreements"] == ["f0"]
    assert result == saved


def test_an_interrupted_test_run_resumes_without_freezing_again(state: Path) -> None:
    with pytest.raises(ValueError):
        run_judges.run_test(JUDGE_ID, classify=_failing)
    frozen_at = _judge(state)["frozen_at"]

    result = run_judges.run_test(JUDGE_ID, classify=_one_missed_failure)

    assert result["tnr"] == 0.75
    assert _judge(state)["frozen_at"] == frozen_at


def test_the_test_run_reads_the_saved_inputs(state: Path) -> None:
    run_judges.run_test(JUDGE_ID, classify=_one_missed_failure)

    assert os.environ["CARTWHEEL_JUDGE_TRACE_SOURCE"] == str(state / "hw5_trace_inputs.json")


def test_command_line_runs_the_test_split(
    state: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The command line calls the live model; swap in the offline classifier.
    real = run_judges.run_test

    def offline(judge_id: str) -> dict[str, object]:
        return real(judge_id, classify=_one_missed_failure)

    monkeypatch.setattr(run_judges, "run_test", offline)

    run_judges.main(["test", JUDGE_ID])

    printed = json.loads(capsys.readouterr().out)
    assert printed["judge_id"] == JUDGE_ID
    assert printed["disagreements"] == ["f0"]


def test_command_line_test_needs_a_judge_id(state: Path) -> None:
    with pytest.raises(SystemExit):
        run_judges.main(["test"])
