"""Homework 5 steps for building and evaluating one LLM judge."""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict

from dotenv import load_dotenv

from analysis.helpers import _state, freeze_judge, judge_alignment, register_judge, run_judge, split_labels
from analysis.helpers.guards import is_frozen
from analysis.helpers.normalization import SessionGroup, TraceRecord
from analysis.review_app.sessions import load_sessions
from analysis.review_app.view import _session_context, _system_prompt

type Message = dict[str, object]

INPUTS_FILE = "hw5_trace_inputs.json"
_CONTEXT_KEYS = ("User role", "User id", "Store id")


class InputsSummary(TypedDict):
    """What prepare_inputs saved."""

    records: int
    repeated_runs_dropped: list[str]


class InputRecord(TypedDict):
    """One judge input: the judged turn's id and the messages the judge reads."""

    trace_id: str
    trace: list[Message]


class Evidence(TypedDict):
    """One review note that supports a label."""

    note_id: str
    quote: str | None
    note: str


class ExportedLabel(TypedDict):
    """One HW5 label: 1 for Pass (failure absent), 0 for Fail."""

    trace_id: str
    label: int
    source: str
    label_id: str
    evidence: list[Evidence]


def export_labels(mode: str) -> dict[str, int]:
    """Export one mode's HW4 labels to the HW5 convention.

    Writes ``analysis/state/hw5_labels/<mode>.jsonl`` with the live label per
    trace, 1 for Pass and 0 for Fail, plus the review notes linked to the
    mode as evidence. The HW4 label file is left unchanged. Rerun it after
    any label change, since the review app writes only the HW4 file.

    Args:
        mode: the failure mode name, as listed in ``patterns.json``.

    Returns:
        The class counts, as ``{"pass": n, "fail": n}``.
    """
    live = _live_hw4_labels(mode)
    evidence = _mode_evidence(mode)
    rows = [_to_hw5(label, evidence.get(label["trace_id"], [])) for label in live]
    _write_hw5_labels(mode, rows)
    return _class_counts(rows)


def _live_hw4_labels(mode: str) -> list[dict[str, object]]:
    # The HW4 file is an append-only log: drop superseded records, then the
    # last record written for a trace is its live label.
    rows = _state.read_jsonl(_state.state_path("labels", f"{mode}.jsonl"))
    live: dict[str, dict[str, object]] = {}
    for row in rows:
        if not row.get("superseded_by"):
            live[str(row["trace_id"])] = row
    return list(live.values())


def _mode_evidence(mode: str) -> dict[str, list[Evidence]]:
    patterns = _state.read_json(_state.state_path("patterns.json"), {"modes": []})
    note_ids = next(
        (set(m.get("note_ids", [])) for m in patterns["modes"] if m.get("name") == mode),
        set(),
    )
    notes = _state.read_json(_state.state_path("annotations.json"), {"annotations": []})
    by_trace: dict[str, list[Evidence]] = {}
    for note in notes["annotations"]:
        if note["id"] in note_ids and not note.get("removed_ts"):
            by_trace.setdefault(str(note["trace_id"]), []).append(
                Evidence(note_id=note["id"], quote=note.get("quote"), note=note["note"])
            )
    return by_trace


def _to_hw5(row: dict[str, object], evidence: list[Evidence]) -> ExportedLabel:
    return ExportedLabel(
        trace_id=str(row["trace_id"]),
        label=1 - int(str(row["label"])),
        source=str(row.get("source", "human")),
        label_id=str(row.get("label_id", "")),
        evidence=evidence,
    )


def _write_hw5_labels(mode: str, rows: list[ExportedLabel]) -> Path:
    path = _state.state_path("hw5_labels", f"{mode}.jsonl")
    _state.write_jsonl(path, rows)
    return path


def _class_counts(rows: list[ExportedLabel]) -> dict[str, int]:
    passed = sum(row["label"] == 1 for row in rows)
    return {"pass": passed, "fail": len(rows) - passed}


def prepare_inputs(
    mode: str = "misses_store_orders",
    load: Callable[[], list[SessionGroup]] | None = None,
) -> InputsSummary:
    """Save the judge input for every labeled turn of ``mode``.

    Writes ``analysis/state/hw5_trace_inputs.json``: a JSON list with one
    record per labeled turn, holding only ``trace_id`` and ``trace``. The
    trace starts with the session context (caller role, user id, store id),
    then every earlier turn of the session, then the judged turn. Labels,
    notes and scenario metadata are left out. When a scenario ran in several
    sessions, only its first session is kept. Run it once: every prompt
    version must read the same file.

    Args:
        mode: the failure mode whose HW5 labels select the turns.
        load: returns the reviewed sessions, oldest first. Defaults to the
            review app's loader (Langfuse, else the local export).

    Returns:
        The number of saved records and the labeled turns dropped as
        repeated scenario runs.

    Raises:
        ValueError: a labeled turn is in none of the sessions.
    """
    labeled = _hw5_labeled_ids(mode)
    sessions = _labeled_sessions((load or _reviewed_sessions)(), labeled)
    sessions, dropped = _first_run_per_scenario(sessions)
    records = _input_records(sessions, labeled)
    _check_every_label_has_input(labeled, records, dropped)
    _state.write_json(_state.state_path(INPUTS_FILE), records)
    return InputsSummary(records=len(records), repeated_runs_dropped=sorted(labeled & dropped))


def _reviewed_sessions() -> list[SessionGroup]:
    return load_sessions()["sessions"]


def _hw5_labeled_ids(mode: str) -> set[str]:
    rows = _state.read_jsonl(_state.state_path("hw5_labels", f"{mode}.jsonl"))
    return {str(row["trace_id"]) for row in rows}


def _labeled_sessions(sessions: list[SessionGroup], labeled: set[str]) -> list[SessionGroup]:
    return [s for s in sessions if any(str(t["id"]) in labeled for t in s["traces"])]


def _first_run_per_scenario(
    sessions: list[SessionGroup],
) -> tuple[list[SessionGroup], set[str]]:
    # A rerun of a scenario repeats the same customer messages, so it adds
    # almost nothing and could leak across splits. Sessions are oldest first.
    kept: list[SessionGroup] = []
    seen: set[str] = set()
    dropped: set[str] = set()
    for session in sessions:
        scenario = _scenario_id(session["traces"][0])
        if scenario and scenario in seen:
            dropped.update(str(trace["id"]) for trace in session["traces"])
            continue
        if scenario:
            seen.add(scenario)
        kept.append(session)
    return kept, dropped


def _scenario_id(trace: TraceRecord) -> str | None:
    meta = trace.get("meta")
    scenario = meta.get("scenario_id") if isinstance(meta, dict) else None
    return str(scenario) if scenario else None


def _input_records(sessions: list[SessionGroup], labeled: set[str]) -> list[InputRecord]:
    records: list[InputRecord] = []
    for session in sessions:
        context = _context_message(session["traces"][0])
        history: list[Message] = []
        for trace in session["traces"]:
            history = history + [_judge_message(m) for m in _trace_messages(trace)]
            if str(trace["id"]) in labeled:
                records.append(InputRecord(trace_id=str(trace["id"]), trace=[context, *history]))
    return records


def _context_message(trace: TraceRecord) -> Message:
    # CLI runs carry no system prompt in their input; their role is in the
    # trace metadata instead.
    context = _session_context(_system_prompt(trace.get("input")))
    meta = trace.get("meta")
    if "User role" not in context and isinstance(meta, dict) and meta.get("role"):
        context["User role"] = str(meta["role"])
    lines = "; ".join(f"{key}: {context[key]}" for key in _CONTEXT_KEYS if key in context)
    return {"role": "system", "text": f"Session context: {lines}"}


def _trace_messages(trace: TraceRecord) -> list[Message]:
    steps = trace.get("trace")
    return [dict(step) for step in steps if isinstance(step, dict)] if isinstance(steps, list) else []


def _judge_message(message: Message) -> Message:
    # The helper that renders a trace for the judge prints a tool call's
    # arguments but not its name, so the name goes inside the arguments.
    if message.get("role") == "tool_call":
        name = message.get("name")
        return {"role": "tool_call", "name": name,
                "arguments": {"name": name, "arguments": message.get("arguments")}}
    if message.get("role") == "tool_result":
        return {"role": "tool_result", "name": message.get("name"), "content": message.get("content")}
    return {"role": message.get("role"), "text": message.get("text")}


def _check_every_label_has_input(
    labeled: set[str], records: list[InputRecord], dropped: set[str]
) -> None:
    missing = labeled - {record["trace_id"] for record in records} - dropped
    if missing:
        raise ValueError(f"labeled turns missing from the sessions: {sorted(missing)}")


_SPLITS = ("train", "dev", "test")


def split_data(mode: str = "misses_store_orders", seed: int = 7) -> dict[str, list[str]]:
    """Split the labeled turns of ``mode`` into train, dev and test, once.

    Only turns with a saved judge input are split, stratified by label at
    20% train, 40% dev and 40% test, with at least 10 of each class in dev
    and test. The split is saved under ``mode`` in ``analysis/state/splits.json``,
    leaving other modes untouched. When ``mode`` is already split, the saved
    split is returned and nothing is rewritten, so it cannot be reshuffled.

    Args:
        mode: the failure mode to split.
        seed: shuffle seed, used only for the first split.

    Returns:
        ``{"train": [...], "dev": [...], "test": [...]}`` of trace ids.

    Raises:
        GuardViolation: a class is too small for the split.
    """
    saved = _saved_split(mode)
    return saved if saved is not None else _new_split(mode, seed)


def _saved_split(mode: str) -> dict[str, list[str]] | None:
    splits = _state.read_json(_state.state_path("splits.json"), default={})
    saved = splits.get(mode)
    return {name: list(saved[name]) for name in _SPLITS} if saved else None


def _new_split(mode: str, seed: int) -> dict[str, list[str]]:
    records = _state.read_json(_state.state_path(INPUTS_FILE), default=[])
    return split_labels(
        mode,
        fractions=(0.20, 0.40, 0.40),
        seed=seed,
        min_per_class=10,
        eligible_trace_ids=[str(record["trace_id"]) for record in records],
    )


# A dated snapshot, so the provider cannot change the judge between runs.
JUDGE_MODEL = "gpt-4o-mini-2024-07-18"
_TRACE_SOURCE_ENV = "CARTWHEEL_JUDGE_TRACE_SOURCE"

type Classifier = Callable[[str, list[str]], dict[str, int]]


class DevelopmentResult(TypedDict):
    """One prompt version's development run."""

    judge_id: str
    metrics: dict[str, object]


def run_development(
    mode: str,
    prompt_path: str | Path,
    classify: Classifier | None = None,
) -> DevelopmentResult:
    """Run one prompt version on the dev split and save its metrics.

    The prompt is registered as a new judge version, unless the same prompt
    text was already registered on the same model, in which case that judge
    is resumed and only its missing predictions are made. When the latest
    version has no predictions (its run failed before any), an edited prompt
    replaces it and keeps its version number. The judge reads
    ``analysis/state/hw5_trace_inputs.json`` unless
    ``CARTWHEEL_JUDGE_TRACE_SOURCE`` is already set. Metrics (TPR, TNR,
    their 95% Wilson intervals, confusion counts and disagreements) are
    written to ``analysis/report/dev-<judge_id>.json``. Without ``classify``
    this calls the judge model and costs money; the model's key must already
    be in the environment (the ``develop`` command line step loads ``.env``).

    Args:
        mode: the failure mode the prompt judges.
        prompt_path: the prompt file, e.g. ``analysis/prompts/<mode>-v0.txt``.
        classify: replaces the live judge model, for tests.

    Returns:
        The judge id and its development metrics.
    """
    _use_saved_inputs()
    judge_id = _judge_for(mode, Path(prompt_path).read_text())
    run_judge(judge_id, split="dev", batch_size=10, classify=classify)
    metrics = _dev_metrics(judge_id)
    _write_dev_report(judge_id, metrics)
    return DevelopmentResult(judge_id=judge_id, metrics=metrics)


def _use_saved_inputs() -> None:
    os.environ.setdefault(_TRACE_SOURCE_ENV, str(_state.state_path(INPUTS_FILE)))


def _judge_for(mode: str, prompt_text: str) -> str:
    # Resuming an interrupted run must not register a duplicate version.
    history = _state.read_json(_history_path(mode), {"versions": []})
    for version in history["versions"]:
        judge = _state.read_json(_judge_path(str(version["judge_id"])), {})
        if judge.get("prompt_text") == prompt_text and judge.get("model") == JUDGE_MODEL:
            return str(version["judge_id"])
    _drop_unused_latest(mode, history)
    return register_judge(mode=mode, prompt_text=prompt_text, judge_model=JUDGE_MODEL)["judge_id"]


def _drop_unused_latest(mode: str, history: dict[str, list[dict[str, str]]]) -> None:
    # A version whose run failed before any prediction was never measured,
    # so an edited prompt takes its number instead of spending a revision.
    if not history["versions"]:
        return
    latest = str(history["versions"][-1]["judge_id"])
    if _state.read_json(_judge_path(latest), {}).get("predictions"):
        return
    _judge_path(latest).unlink(missing_ok=True)
    history["versions"].pop()
    _state.write_json(_history_path(mode), history)


def _history_path(mode: str) -> Path:
    return _state.state_path("judges", f"_history_{mode}.json")


def _judge_path(judge_id: str) -> Path:
    return _state.state_path("judges", f"{judge_id}.json")


def _dev_metrics(judge_id: str) -> dict[str, object]:
    return {"judge_id": judge_id, **judge_alignment(judge_id, split="dev")}


def _write_dev_report(judge_id: str, metrics: dict[str, object]) -> None:
    _write_report("dev", judge_id, metrics)


def _write_report(split: str, judge_id: str, metrics: dict[str, object]) -> None:
    _state.write_json(_state.state_root().parent / "report" / f"{split}-{judge_id}.json", metrics)


def run_test(judge_id: str, classify: Classifier | None = None) -> dict[str, object]:
    """Freeze the chosen judge, run it on the test split and save its metrics.

    The judge is frozen first, which locks its prompt and opens the test
    split. Run this once, on the final version. If a run stops partway,
    rerun it: an already frozen judge is not frozen again, and only the
    missing test predictions are made. Metrics (TPR, TNR, their 95% Wilson
    intervals, confusion counts, class counts as ``pass`` and ``fail``, and
    disagreements) are written to ``analysis/report/test-<judge_id>.json``.
    Without ``classify`` this calls the judge model and costs money; the
    model's key must already be in the environment.

    Args:
        judge_id: the judge version to freeze and test, e.g.
            ``misses_store_orders-v2``.
        classify: replaces the live judge model, for tests.

    Returns:
        The saved test metrics.
    """
    _use_saved_inputs()
    _freeze_once(judge_id)
    run_judge(judge_id, split="test", batch_size=10, classify=classify)
    metrics = _test_metrics(judge_id)
    _write_report("test", judge_id, metrics)
    return metrics


def _freeze_once(judge_id: str) -> None:
    # Freezing is one-way; a resumed run finds the judge already frozen.
    if not is_frozen(_state.read_json(_judge_path(judge_id), {})):
        freeze_judge(judge_id)


def _test_metrics(judge_id: str) -> dict[str, object]:
    alignment = judge_alignment(judge_id, split="test")
    counts = {"pass": alignment["tp"] + alignment["fn"], "fail": alignment["tn"] + alignment["fp"]}
    return {"judge_id": judge_id, **alignment, **counts}


_STEPS: dict[str, Callable[[str], object]] = {
    "export_labels": export_labels,
    "prepare_inputs": prepare_inputs,
    "split_data": split_data,
}


_DEVELOP = "develop"
_TEST = "test"
_DEFAULT_MODE = "misses_store_orders"


def main(argv: list[str] | None = None) -> None:
    """Run one step from the command line and print its result as JSON.

    Usage: ``uv run python -m analysis.run_judges <step> [mode]``, where
    ``step`` is ``export_labels``, ``prepare_inputs`` or ``split_data`` and
    ``mode`` defaults to ``misses_store_orders``.

    ``uv run python -m analysis.run_judges develop [mode] --prompt <file>``
    runs that prompt on the dev split with the judge model, which costs
    money, and prints its judge id and metrics (see ``run_development``).

    ``uv run python -m analysis.run_judges test <judge_id>`` freezes that
    judge, runs it on the test split with the judge model, which costs
    money, and prints its test metrics (see ``run_test``).

    The ``.env`` file in the current directory is loaded first, so the judge
    model's key comes from it. Variables already set in the environment win.

    Args:
        argv: the arguments after the program name. Defaults to ``sys.argv``.

    Raises:
        SystemExit: the arguments are invalid, ``develop`` has no
            ``--prompt``, or ``test`` has no judge id.
    """
    _load_env_file()
    step, mode, prompt = _parse_args(argv)
    _print_json(_run_step(step, mode, prompt))


def _load_env_file() -> None:
    load_dotenv(Path.cwd() / ".env")


def _parse_args(argv: list[str] | None) -> tuple[str, str, str | None]:
    parser = argparse.ArgumentParser(prog="analysis.run_judges")
    parser.add_argument("step", choices=sorted([*_STEPS, _DEVELOP, _TEST]))
    parser.add_argument("mode", nargs="?", help=f"the mode (default {_DEFAULT_MODE}), or the judge id for test")
    parser.add_argument("--prompt", help="the prompt file, required by develop")
    args = parser.parse_args(argv)
    if args.step == _DEVELOP and not args.prompt:
        parser.error("develop needs --prompt <file>")
    if args.step == _TEST and not args.mode:
        parser.error("test needs the judge id, e.g. misses_store_orders-v2")
    return str(args.step), str(args.mode or _DEFAULT_MODE), args.prompt


def _run_step(step: str, mode: str, prompt: str | None) -> object:
    if step == _DEVELOP and prompt:
        return run_development(mode, prompt)
    if step == _TEST:
        return run_test(mode)
    return _STEPS[step](mode)


def _print_json(result: object) -> None:
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
