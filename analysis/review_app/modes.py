"""The failure modes the review page shows, read from patterns.json.

patterns.json is the single source of the failure modes. Each mode comes back
with its definition, how many of its traces fall in each review batch, its
total, the ids of the notes that support it, and the ids of the notes that
explain its close negatives, its likely evaluator, the requirements it
enforces and the product changes it calls for. The spec revisions not tied to
any one mode are listed apart. Batches sharing a number
(batch_1_random, batch_1_clusters) count as one batch.
"""

from __future__ import annotations

import re
from typing import Literal, NotRequired, TypedDict

from analysis.helpers._state import read_json, state_path, write_json
from analysis.review_app import notes
from analysis.review_app.batches import Batch, load_batches


class Requirement(TypedDict):
    kind: str
    id: str
    text: str


class SpecRevision(TypedDict):
    id: str
    text: str
    product_changes: list[str]


class Pattern(TypedDict):
    name: str
    definition: str
    nearest_mode: NotRequired[str | None]
    boundary: NotRequired[str]
    status: str
    example_trace_ids: list[str]
    close_negative_trace_ids: NotRequired[list[str]]
    note_ids: list[str]
    close_negative_note_ids: NotRequired[list[str]]
    evaluator_type: NotRequired[str]
    requirement_source: NotRequired[list[Requirement]]
    product_changes: NotRequired[list[str]]


class Patterns(TypedDict):
    modes: list[Pattern]
    spec_revisions: NotRequired[list[SpecRevision]]


class BatchCount(TypedDict):
    batch: int
    count: int


class ModeView(TypedDict):
    name: str
    definition: str
    nearest_mode: str | None
    boundary: str | None
    status: str
    batch_counts: list[BatchCount]
    total: int
    note_ids: list[str]
    example_trace_ids: list[str]
    close_negative_trace_ids: list[str]
    close_negative_note_ids: list[str]
    evaluator_type: str | None
    requirements: list[Requirement]
    product_changes: list[str]


class UnknownMode(LookupError):
    """No mode in patterns.json has this name."""


class BadBoundary(ValueError):
    """The boundary's nearest mode or text can't be saved."""


class BadNoteKind(ValueError):
    """The kind is not failure or close_negative, or the mode doesn't link the note."""


type NoteKind = Literal["failure", "close_negative"]

_NOTE_KINDS: tuple[NoteKind, ...] = ("failure", "close_negative")


def list_modes() -> list[ModeView]:
    """Return every failure mode, in the order patterns.json lists them."""
    patterns = _patterns()
    batch_of = _batch_numbers(load_batches())
    return [_view(pattern, batch_of) for pattern in patterns]


def list_spec_revisions() -> list[SpecRevision]:
    """Return the spec revisions not tied to any one mode, in file order."""
    return _saved().get("spec_revisions", [])


def save_boundary(name: str, nearest_mode: str | None, boundary: str) -> ModeView:
    """Write a mode's nearest mode (None when it has no close neighbour) and boundary, and return the mode."""
    patterns = _patterns()
    pattern = _find(patterns, name)
    text = _checked_boundary(patterns, name, nearest_mode, boundary)
    _write(patterns, pattern, nearest_mode, text)
    return _view(pattern, _batch_numbers(load_batches()))


def save_note_kind(name: str, note_id: str, kind: str) -> ModeView:
    """Count one of a mode's notes as a failure or as a close negative, and return the mode.

    The note's turn follows it: the turn is one of the mode's examples while
    any of its notes counts as a failure, else a close negative while any of
    its notes counts as one.

    Raises:
        UnknownMode: no mode has this name.
        BadNoteKind: the kind is not failure or close_negative, or the mode
            lists the note neither as a failure nor as a close negative.
    """
    patterns = _patterns()
    pattern = _find(patterns, name)
    _move_note(pattern, note_id, _checked_kind(pattern, note_id, kind))
    _place_turn(pattern, _trace_of(note_id))
    _save_modes(patterns)
    return _view(pattern, _batch_numbers(load_batches()))


def _checked_kind(pattern: Pattern, note_id: str, kind: str) -> NoteKind:
    for known in _NOTE_KINDS:
        if kind == known:
            break
    else:
        raise BadNoteKind(f"kind {kind} is neither failure nor close_negative")
    if note_id not in pattern["note_ids"] + pattern.get("close_negative_note_ids", []):
        raise BadNoteKind(f"{pattern['name']} links no note {note_id}")
    return known


def _move_note(pattern: Pattern, note_id: str, kind: NoteKind) -> None:
    # A note already of that kind keeps its place; a moved one goes to the end of its new list.
    is_failure = kind == "failure"
    failures = _with_or_without(pattern["note_ids"], note_id, is_failure)
    negatives = _with_or_without(pattern.get("close_negative_note_ids", []), note_id, not is_failure)
    pattern["note_ids"] = failures
    pattern["close_negative_note_ids"] = negatives


def _save_modes(patterns: list[Pattern]) -> None:
    path = state_path("patterns.json")
    saved: dict[str, object] = read_json(path)
    write_json(path, {**saved, "modes": patterns})


def _trace_of(note_id: str) -> str:
    for note in notes.list_notes():
        if note.get("id") == note_id:
            return str(note["trace_id"])
    raise notes.UnknownNote(note_id)


def _place_turn(pattern: Pattern, trace_id: str) -> None:
    turn_notes = {str(n["id"]) for n in notes.list_notes() if n.get("trace_id") == trace_id}
    is_failure = bool(turn_notes & set(pattern["note_ids"]))
    is_negative = not is_failure and bool(turn_notes & set(pattern.get("close_negative_note_ids", [])))
    pattern["example_trace_ids"] = _with_or_without(pattern["example_trace_ids"], trace_id, is_failure)
    pattern["close_negative_trace_ids"] = _with_or_without(pattern.get("close_negative_trace_ids", []), trace_id, is_negative)


def _with_or_without(trace_ids: list[str], trace_id: str, keep: bool) -> list[str]:
    without = [t for t in trace_ids if t != trace_id]
    if not keep:
        return without
    return trace_ids if trace_id in trace_ids else [*without, trace_id]


def _patterns() -> list[Pattern]:
    return _saved()["modes"]


def _saved() -> Patterns:
    saved: Patterns = read_json(state_path("patterns.json"), default={"modes": []})
    return saved


def _find(patterns: list[Pattern], name: str) -> Pattern:
    for pattern in patterns:
        if pattern["name"] == name:
            return pattern
    raise UnknownMode(name)


def _checked_boundary(patterns: list[Pattern], name: str, nearest_mode: str | None, boundary: str) -> str:
    if nearest_mode == name:
        raise BadBoundary(f"{name} can't be its own nearest mode (itself)")
    if nearest_mode is not None and nearest_mode not in {pattern["name"] for pattern in patterns}:
        raise BadBoundary(f"nearest mode {nearest_mode} is not a failure mode")
    if not boundary.strip():
        raise BadBoundary("the boundary text is empty")
    return boundary.strip()


def _write(patterns: list[Pattern], pattern: Pattern, nearest_mode: str | None, boundary: str) -> None:
    pattern["nearest_mode"] = nearest_mode
    pattern["boundary"] = boundary
    _save_modes(patterns)


def _batch_numbers(batches: list[Batch]) -> dict[str, int]:
    """Each batched trace's batch number: 1 for batch_1_random, and so on."""
    return {trace_id: _number(batch["name"]) for batch in batches for trace_id in batch["trace_ids"]}


def _number(batch_name: str) -> int:
    match = re.match(r"batch_(\d+)", batch_name)
    if not match:
        raise ValueError(f"batch file {batch_name} does not start with batch_<number>")
    return int(match[1])


def _view(pattern: Pattern, batch_of: dict[str, int]) -> ModeView:
    traces = pattern["example_trace_ids"]
    batches = [_batch_of(trace_id, pattern, batch_of) for trace_id in traces]
    return {
        "name": pattern["name"],
        "definition": pattern["definition"],
        "nearest_mode": pattern.get("nearest_mode"),
        "boundary": pattern.get("boundary"),
        "status": pattern["status"],
        "batch_counts": [{"batch": n, "count": batches.count(n)} for n in sorted(set(batch_of.values()))],
        "total": len(traces),
        "note_ids": pattern["note_ids"],
        "example_trace_ids": traces,
        "close_negative_trace_ids": pattern.get("close_negative_trace_ids", []),
        "close_negative_note_ids": pattern.get("close_negative_note_ids", []),
        "evaluator_type": pattern.get("evaluator_type"),
        "requirements": pattern.get("requirement_source", []),
        "product_changes": pattern.get("product_changes", []),
    }


def _batch_of(trace_id: str, pattern: Pattern, batch_of: dict[str, int]) -> int:
    if trace_id not in batch_of:
        raise ValueError(f"trace {trace_id} of {pattern['name']} is in no batch file")
    return batch_of[trace_id]
