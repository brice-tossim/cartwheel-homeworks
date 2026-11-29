"""Tests for running one judge prompt version on the development split.

Each prompt version is registered once, run on dev with the saved judge
inputs, and its metrics are saved to analysis/report/dev-<judge_id>.json.
Rerunning the same prompt resumes the same judge instead of registering a
new version.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from analysis import run_judges

MODE = "misses_store_orders"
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
    splits = {MODE: {"train": [], "dev": sorted(PASSES + FAILS), "test": []}}
    (root / "splits.json").write_text(json.dumps(splits))
    return root


@pytest.fixture
def prompt(tmp_path: Path) -> Path:
    path = tmp_path / f"{MODE}-v0.txt"
    path.write_text("Judge whether the agent used the store's orders.")
    return path


def _one_missed_failure(prompt_text: str, batch: list[str]) -> dict[str, int]:
    # Right on every turn except f0, which it calls Pass.
    return {tid: 1 if tid.startswith("p") or tid == "f0" else 0 for tid in batch}


def test_development_run_saves_the_metrics(state: Path, prompt: Path) -> None:
    result = run_judges.run_development(MODE, prompt, classify=_one_missed_failure)

    assert result["judge_id"] == f"{MODE}-v0"
    saved = json.loads((state.parent / "report" / f"dev-{MODE}-v0.json").read_text())
    assert saved["judge_id"] == f"{MODE}-v0"
    assert saved["tpr"] == 1.0
    assert saved["tnr"] == 0.75
    assert saved["disagreements"] == ["f0"]
    assert result["metrics"] == saved


def test_rerunning_the_same_prompt_resumes_the_same_judge(state: Path, prompt: Path) -> None:
    run_judges.run_development(MODE, prompt, classify=_one_missed_failure)
    calls: list[str] = []

    def counting(prompt_text: str, batch: list[str]) -> dict[str, int]:
        calls.extend(batch)
        return _one_missed_failure(prompt_text, batch)

    again = run_judges.run_development(MODE, prompt, classify=counting)

    assert again["judge_id"] == f"{MODE}-v0"
    assert calls == []
    history = json.loads((state / "judges" / f"_history_{MODE}.json").read_text())
    assert len(history["versions"]) == 1


def test_an_edited_prompt_is_a_new_version(state: Path, prompt: Path) -> None:
    run_judges.run_development(MODE, prompt, classify=_one_missed_failure)
    prompt.write_text("Judge whether the agent used the store's orders. Read the store ids.")

    revised = run_judges.run_development(MODE, prompt, classify=_one_missed_failure)

    assert revised["judge_id"] == f"{MODE}-v1"


def test_the_judge_reads_the_saved_inputs(state: Path, prompt: Path) -> None:
    run_judges.run_development(MODE, prompt, classify=_one_missed_failure)

    assert os.environ["CARTWHEEL_JUDGE_TRACE_SOURCE"] == str(state / "hw5_trace_inputs.json")
