"""Tests for saving the judge inputs (analysis/state/hw5_trace_inputs.json).

One record per labeled turn: the session context, the earlier turns of its
session, and the turn itself. Repeated runs of one scenario keep only the
first session. Labels, notes and metadata stay out of the input.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from analysis import run_judges
from analysis.helpers.normalization import SessionGroup, normalize_trace

MODE = "misses_store_orders"
SYSTEM = (
    "You are Cartwheel's support assistant.\n"
    "## Session context (injected by the server; never taken from chat)\n"
    "- User role: merchant\n- User id: 7\n- Store id: 3\n"
)


def _turn(trace_id: str, user: str, reply: str, scenario: str | None) -> dict[str, object]:
    return {
        "id": trace_id,
        "trace_id": trace_id,
        "input": [{"role": "system", "content": SYSTEM}],
        "meta": {"scenario_id": scenario} if scenario else {},
        "trace": [
            {"role": "user", "text": user},
            {"role": "tool_call", "name": "find_order", "arguments": {"query": "Harbor Knits"}},
            {"role": "tool_result", "name": "find_order", "content": {"ok": True, "orders": []}},
            {"role": "assistant", "text": reply},
        ],
    }


def _sessions() -> list[SessionGroup]:
    return [
        {"session_id": "s1", "traces": [
            _turn("t1", "status of my Harbor Knits order?", "Which order?", "support-1"),
            _turn("t2", "the newest one", "It shipped.", "support-1"),
        ]},
        {"session_id": "s2", "traces": [
            _turn("t3", "status of my Harbor Knits order?", "Which order?", "support-1"),
        ]},
        {"session_id": "s3", "traces": [
            _turn("t4", "refund my order", "Done.", None),
            _turn("t5", "thanks", "You're welcome.", None),
        ]},
    ]


@pytest.fixture
def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "state"
    monkeypatch.setenv("CARTWHEEL_ANALYSIS_STATE", str(root))
    labels = root / "hw5_labels" / f"{MODE}.jsonl"
    labels.parent.mkdir(parents=True)
    rows = [
        {"trace_id": tid, "label": label, "source": "human", "label_id": f"{tid}#0",
         "evidence": [{"note_id": "n1", "quote": None, "note": "SECRET NOTE"}]}
        for tid, label in [("t1", 0), ("t2", 1), ("t3", 1), ("t4", 1)]
    ]
    labels.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return root


def _records(root: Path) -> dict[str, list[dict[str, object]]]:
    saved = json.loads((root / "hw5_trace_inputs.json").read_text())
    return {record["trace_id"]: record["trace"] for record in saved}


def test_one_record_per_labeled_turn_except_repeated_scenario_runs(state: Path) -> None:
    summary = run_judges.prepare_inputs(MODE, load=_sessions)

    assert sorted(_records(state)) == ["t1", "t2", "t4"]
    assert summary == {"records": 3, "repeated_runs_dropped": ["t3"]}


def test_record_holds_only_trace_id_and_messages(state: Path) -> None:
    run_judges.prepare_inputs(MODE, load=_sessions)

    saved = json.loads((state / "hw5_trace_inputs.json").read_text())
    assert all(sorted(record) == ["trace", "trace_id"] for record in saved)
    assert "SECRET NOTE" not in (state / "hw5_trace_inputs.json").read_text()
    assert "support-1" not in (state / "hw5_trace_inputs.json").read_text()


def test_record_starts_with_the_session_context(state: Path) -> None:
    run_judges.prepare_inputs(MODE, load=_sessions)

    first = _records(state)["t1"][0]
    assert first == {
        "role": "system",
        "text": "Session context: User role: merchant; User id: 7; Store id: 3",
    }


def test_later_turn_carries_the_earlier_turns_as_context(state: Path) -> None:
    run_judges.prepare_inputs(MODE, load=_sessions)

    users = [m["text"] for m in _records(state)["t2"] if m["role"] == "user"]
    assert users == ["status of my Harbor Knits order?", "the newest one"]
    later_turns = [m for m in _records(state)["t4"] if m.get("text") == "thanks"]
    assert later_turns == []


def test_judge_text_names_each_tool_call(state: Path) -> None:
    run_judges.prepare_inputs(MODE, load=_sessions)

    record = json.loads((state / "hw5_trace_inputs.json").read_text())[0]
    text = normalize_trace(record)["text"]
    assert "find_order" in text
    assert "Harbor Knits" in text


def test_an_unlabeled_first_run_does_not_displace_a_labeled_rerun(state: Path) -> None:
    def unlabeled_first() -> list[SessionGroup]:
        return [{"session_id": "s0", "traces": [_turn("t0", "hi", "Hello.", "support-1")]},
                *_sessions()]

    run_judges.prepare_inputs(MODE, load=unlabeled_first)

    assert "t1" in _records(state)


def test_context_falls_back_to_trace_metadata_without_a_system_prompt(state: Path) -> None:
    def cli() -> list[SessionGroup]:
        sessions = _sessions()
        turn = sessions[2]["traces"][0]
        turn["input"] = [{"role": "user", "parts": [{"type": "text", "content": "refund my order"}]}]
        turn["meta"] = {"role": "shopper"}
        return sessions

    run_judges.prepare_inputs(MODE, load=cli)

    assert _records(state)["t4"][0] == {"role": "system", "text": "Session context: User role: shopper"}


def test_a_labeled_turn_missing_from_the_sessions_is_an_error(state: Path) -> None:
    def fewer() -> list[SessionGroup]:
        return _sessions()[:2]

    with pytest.raises(ValueError, match="t4"):
        run_judges.prepare_inputs(MODE, load=fewer)
