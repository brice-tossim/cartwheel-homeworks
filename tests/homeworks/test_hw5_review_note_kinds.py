"""Tests for counting a mode's note as a failure or as a close negative.

Moving a note moves its id between the mode's failure notes and its close
negatives in patterns.json; a note the mode doesn't list yet joins the list of
its kind. The note's turn follows: it is one of the mode's
examples while any of its notes counts as a failure, else a close negative
while any of its notes counts as one.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from analysis.review_app import modes, notes


@pytest.fixture
def state(analysis_state: Path) -> Path:
    (analysis_state / "batches").mkdir(exist_ok=True)
    rows = [{"trace_id": t, "selected_at": "2026-10-20T00:00:00+00:00"} for t in ("t1", "t2", "t3")]
    (analysis_state / "batches" / "batch_1_random.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    notes = [
        {"id": "n1", "trace_id": "t1", "note": "Missed the store."},
        {"id": "n2", "trace_id": "t2", "note": "Also missed it."},
        {"id": "n3", "trace_id": "t2", "note": "Missed it again."},
        {"id": "n4", "trace_id": "t3", "note": "Found the orders the long way."},
        {"id": "n5", "trace_id": "t3", "note": "Asked for the order number the orders hold."},
    ]
    (analysis_state / "annotations.json").write_text(json.dumps({"annotations": notes}))
    mode = {
        "name": "m",
        "definition": "m definition.",
        "status": "candidate",
        "example_trace_ids": ["t1", "t2"],
        "note_ids": ["n1", "n2", "n3"],
        "close_negative_trace_ids": ["t3"],
        "close_negative_note_ids": ["n4"],
    }
    other = {"name": "o", "definition": "o.", "status": "candidate", "example_trace_ids": ["t1"], "note_ids": ["n1"]}
    (analysis_state / "patterns.json").write_text(json.dumps({"modes": [mode, other], "spec_revisions": []}))
    return analysis_state


def _stored(state: Path, name: str = "m") -> dict[str, object]:
    found: dict[str, object] = next(m for m in json.loads((state / "patterns.json").read_text())["modes"] if m["name"] == name)
    return found


def test_a_failure_note_becomes_a_close_negative_and_its_turn_follows(state: Path) -> None:
    saved = modes.save_note_kind("m", "n1", "close_negative")

    stored = _stored(state)
    assert (stored["note_ids"], stored["close_negative_note_ids"]) == (["n2", "n3"], ["n4", "n1"])
    assert (stored["example_trace_ids"], stored["close_negative_trace_ids"]) == (["t2"], ["t3", "t1"])
    assert saved["note_ids"] == ["n2", "n3"] and saved["total"] == 1


def test_a_turn_with_another_failure_note_stays_an_example(state: Path) -> None:
    modes.save_note_kind("m", "n2", "close_negative")

    stored = _stored(state)
    assert stored["example_trace_ids"] == ["t1", "t2"]
    assert stored["close_negative_trace_ids"] == ["t3"]


def test_a_close_negative_becomes_a_failure_and_its_turn_an_example(state: Path) -> None:
    modes.save_note_kind("m", "n4", "failure")

    stored = _stored(state)
    assert (stored["note_ids"], stored["close_negative_note_ids"]) == (["n1", "n2", "n3", "n4"], [])
    assert (stored["example_trace_ids"], stored["close_negative_trace_ids"]) == (["t1", "t2", "t3"], [])


def test_a_note_already_of_that_kind_changes_nothing(state: Path) -> None:
    before = (state / "patterns.json").read_text()

    modes.save_note_kind("m", "n1", "failure")

    assert json.loads((state / "patterns.json").read_text()) == json.loads(before)


def test_other_modes_and_the_rest_of_the_file_are_kept(state: Path) -> None:
    modes.save_note_kind("m", "n1", "close_negative")

    assert _stored(state, "o")["note_ids"] == ["n1"]
    assert json.loads((state / "patterns.json").read_text())["spec_revisions"] == []


def test_an_unknown_mode_is_refused(state: Path) -> None:
    with pytest.raises(modes.UnknownMode, match="ghost"):
        modes.save_note_kind("ghost", "n1", "close_negative")


def test_a_note_the_mode_does_not_link_yet_gets_linked_and_its_turn_follows(state: Path) -> None:
    modes.save_note_kind("m", "n5", "failure")

    stored = _stored(state)
    assert (stored["note_ids"], stored["close_negative_note_ids"]) == (["n1", "n2", "n3", "n5"], ["n4"])
    assert (stored["example_trace_ids"], stored["close_negative_trace_ids"]) == (["t1", "t2", "t3"], [])


def test_a_bad_kind_is_refused(state: Path) -> None:
    before = (state / "patterns.json").read_text()

    with pytest.raises(modes.BadNoteKind, match="maybe"):
        modes.save_note_kind("m", "n1", "maybe")

    assert (state / "patterns.json").read_text() == before


def test_an_unknown_note_is_refused(state: Path) -> None:
    before = (state / "patterns.json").read_text()

    with pytest.raises(notes.UnknownNote, match="n9"):
        modes.save_note_kind("m", "n9", "failure")

    assert (state / "patterns.json").read_text() == before
