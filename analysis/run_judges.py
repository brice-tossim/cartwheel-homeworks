"""Homework 5 steps for building and evaluating one LLM judge."""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from analysis.helpers import _state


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
