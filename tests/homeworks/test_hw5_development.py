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


def _failing(prompt_text: str, batch: list[str]) -> dict[str, int]:
    raise ValueError("the judge returned an invalid verdict")


def test_a_prompt_edited_after_a_run_with_no_predictions_keeps_its_version(
    state: Path, prompt: Path
) -> None:
    with pytest.raises(ValueError):
        run_judges.run_development(MODE, prompt, classify=_failing)
    prompt.write_text("Judge whether the agent used the store's orders. Read the store ids.")

    result = run_judges.run_development(MODE, prompt, classify=_one_missed_failure)

    assert result["judge_id"] == f"{MODE}-v0"
    judge = json.loads((state / "judges" / f"{MODE}-v0.json").read_text())
    assert judge["prompt_text"] == prompt.read_text()
    history = json.loads((state / "judges" / f"_history_{MODE}.json").read_text())
    assert [v["judge_id"] for v in history["versions"]] == [f"{MODE}-v0"]


def test_a_version_with_predictions_is_never_replaced(state: Path, prompt: Path) -> None:
    run_judges.run_development(MODE, prompt, classify=_one_missed_failure)
    prompt.write_text("Judge whether the agent used the store's orders. Read the store ids.")
    with pytest.raises(ValueError):
        run_judges.run_development(MODE, prompt, classify=_failing)
    prompt.write_text("Judge whether the agent used the store's orders. Check every store id.")

    result = run_judges.run_development(MODE, prompt, classify=_one_missed_failure)

    assert result["judge_id"] == f"{MODE}-v1"
    first = json.loads((state / "judges" / f"{MODE}-v0.json").read_text())
    assert first["predictions"]


def test_command_line_runs_a_prompt_on_dev(
    state: Path, prompt: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The command line calls the live model; swap in the offline classifier.
    real = run_judges.run_development

    def offline(mode: str, prompt_path: str | Path) -> run_judges.DevelopmentResult:
        return real(mode, prompt_path, classify=_one_missed_failure)

    monkeypatch.setattr(run_judges, "run_development", offline)

    run_judges.main(["develop", MODE, "--prompt", str(prompt)])

    printed = json.loads(capsys.readouterr().out)
    assert printed["judge_id"] == f"{MODE}-v0"
    assert printed["metrics"]["disagreements"] == ["f0"]


def test_command_line_loads_the_env_file(
    state: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".env").write_text("CARTWHEEL_TEST_ENV_KEY=from-dotenv\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CARTWHEEL_TEST_ENV_KEY", raising=False)

    run_judges.main(["split_data", MODE])

    assert os.environ["CARTWHEEL_TEST_ENV_KEY"] == "from-dotenv"
    monkeypatch.delenv("CARTWHEEL_TEST_ENV_KEY")


def test_command_line_keeps_a_variable_already_set(
    state: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".env").write_text("CARTWHEEL_TEST_ENV_KEY=from-dotenv\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CARTWHEEL_TEST_ENV_KEY", "from-shell")

    run_judges.main(["split_data", MODE])

    assert os.environ["CARTWHEEL_TEST_ENV_KEY"] == "from-shell"


def test_command_line_develop_needs_a_prompt(state: Path) -> None:
    with pytest.raises(SystemExit):
        run_judges.main(["develop", MODE])


def test_the_judge_reads_the_saved_inputs(state: Path, prompt: Path) -> None:
    run_judges.run_development(MODE, prompt, classify=_one_missed_failure)

    assert os.environ["CARTWHEEL_JUDGE_TRACE_SOURCE"] == str(state / "hw5_trace_inputs.json")
