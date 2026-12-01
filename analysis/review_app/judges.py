"""The Judge tab's data: each judge against the human labels, and the reviews of its disagreements.

A judge is compared with the human labels on the dev split only, so the test
split stays unseen until the judge is frozen. Both verdicts use Pass as the
positive class. Reviews go to analysis/state/judge_reviews/<judge_id>.jsonl,
append-only: the last line for a turn wins and earlier lines stay as the
history.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, TypedDict

from analysis.helpers._state import append_jsonl, read_json, read_jsonl, state_path

# The helpers' own interval, so the tab and the helper reports agree.
from analysis.helpers.tools import _wilson_interval

SPLIT = "dev"
VERDICTS = ("judge_wrong", "label_wrong")

type Verdict = Literal["Pass", "Fail"]


class Disagreement(TypedDict):
    trace_id: str
    human: Verdict
    judge: Verdict
    critique: str


class JudgeSummary(TypedDict):
    judge_id: str
    mode: str
    model: str
    split: str
    n: int
    tp: int
    fn: int
    tn: int
    fp: int
    tpr: float
    tnr: float
    tpr_interval: list[float | None]
    tnr_interval: list[float | None]
    disagreements: list[Disagreement]


class JudgeReview(TypedDict):
    judge_id: str
    trace_id: str
    verdict: str
    why: str
    ts: str


class _JudgeRecord(TypedDict, total=False):
    judge_id: str
    mode: str
    model: str
    prompt_hash: str
    label_convention: str
    predictions: dict[str, dict[str, int]]
    critiques: dict[str, dict[str, str]]


class _Counts(TypedDict):
    tp: int
    fn: int
    tn: int
    fp: int


class UnknownJudge(LookupError):
    """No judge with this id is registered."""


class BadReview(ValueError):
    """The review names an unknown verdict, or a turn the judge agreed on."""


def list_judges() -> list[JudgeSummary]:
    """Return every judge that has dev verdicts, scored against the human labels.

    Returns:
        One summary per judge, in judge id order: the confusion counts, the two
        rates with their 95% intervals, and each disagreement with both
        verdicts and the judge's critique.
    """
    return [_summary(judge) for judge in _judges() if _dev_verdicts(judge)]


def list_reviews() -> list[JudgeReview]:
    """Return the current review of every reviewed disagreement, for every judge."""
    return [review for judge in _judges() for review in _current_reviews(judge["judge_id"]).values()]


def save_review(judge_id: str, trace_id: str, verdict: str, why: str) -> JudgeReview:
    """Record who was right on one disagreement.

    Args:
        judge_id: the judge whose verdict is reviewed.
        trace_id: a turn where the judge and the human label differ.
        verdict: ``"judge_wrong"`` or ``"label_wrong"``.
        why: the reviewer's reason.

    Returns:
        The saved review.

    Raises:
        UnknownJudge: no judge has this id.
        BadReview: the verdict is unknown, or the judge agreed with the label on this turn.

    Side effects:
        Appends a line to analysis/state/judge_reviews/<judge_id>.jsonl.
    """
    judge = _judge(judge_id)
    _check_review(judge, trace_id, verdict)
    review = _review(judge_id, trace_id, verdict, why)
    append_jsonl(_reviews_path(judge_id), review)
    return review


def _judges() -> list[_JudgeRecord]:
    folder = state_path("judges")
    paths = sorted(p for p in folder.glob("*.json") if not p.name.startswith("_")) if folder.exists() else []
    return [read_json(path) for path in paths]


def _judge(judge_id: str) -> _JudgeRecord:
    found = next((judge for judge in _judges() if judge.get("judge_id") == judge_id), None)
    if found is None:
        raise UnknownJudge(judge_id)
    return found


def _summary(judge: _JudgeRecord) -> JudgeSummary:
    verdicts = _dev_verdicts(judge)
    labels = _human_labels(judge["mode"])
    counts = _counts(verdicts, labels)
    return {
        "judge_id": judge["judge_id"],
        "mode": judge["mode"],
        "model": judge.get("model", ""),
        "split": SPLIT,
        "n": len(verdicts),
        **counts,
        "tpr": _rate(counts["tp"], counts["tp"] + counts["fn"]),
        "tnr": _rate(counts["tn"], counts["tn"] + counts["fp"]),
        "tpr_interval": _wilson_interval(counts["tp"], counts["tp"] + counts["fn"]),
        "tnr_interval": _wilson_interval(counts["tn"], counts["tn"] + counts["fp"]),
        "disagreements": _disagreements(judge, verdicts, labels),
    }


def _dev_verdicts(judge: _JudgeRecord) -> dict[str, int]:
    """The judge's Pass (1) / Fail (0) verdict on each labeled dev turn it has judged."""
    stored = judge.get("predictions", {}).get(judge.get("prompt_hash", ""), {})
    labels = _human_labels(judge["mode"])
    flip = judge.get("label_convention") != "pass_positive"
    return {
        tid: 1 - stored[tid] if flip else stored[tid]
        for tid in _dev_ids(judge["mode"])
        if tid in stored and tid in labels
    }


def _dev_ids(mode: str) -> list[str]:
    splits: dict[str, dict[str, list[str]]] = read_json(state_path("splits.json"), default={})
    return splits.get(mode, {}).get(SPLIT, [])


def _human_labels(mode: str) -> dict[str, int]:
    """The live Pass (1) / Fail (0) label per turn; the last line written wins."""
    rows: list[dict[str, object]] = read_jsonl(state_path("hw5_labels", f"{mode}.jsonl"))
    return {str(row["trace_id"]): int(str(row["label"])) for row in rows if not row.get("superseded_by")}


def _counts(verdicts: dict[str, int], labels: dict[str, int]) -> _Counts:
    pairs = [(labels[tid], verdict) for tid, verdict in verdicts.items()]
    return {
        "tp": pairs.count((1, 1)),
        "fn": pairs.count((1, 0)),
        "tn": pairs.count((0, 0)),
        "fp": pairs.count((0, 1)),
    }


def _rate(hits: int, total: int) -> float:
    return round(hits / total, 4) if total else 0.0


def _disagreements(judge: _JudgeRecord, verdicts: dict[str, int], labels: dict[str, int]) -> list[Disagreement]:
    critiques = judge.get("critiques", {}).get(judge.get("prompt_hash", ""), {})
    return [
        {
            "trace_id": tid,
            "human": _word(labels[tid]),
            "judge": _word(verdict),
            "critique": critiques.get(tid, ""),
        }
        for tid, verdict in verdicts.items()
        if verdict != labels[tid]
    ]


def _word(label: int) -> Verdict:
    return "Pass" if label == 1 else "Fail"


def _check_review(judge: _JudgeRecord, trace_id: str, verdict: str) -> None:
    if verdict not in VERDICTS:
        raise BadReview(f"the verdict must be one of {list(VERDICTS)}, not {verdict!r}")
    if trace_id not in {d["trace_id"] for d in _summary(judge)["disagreements"]}:
        raise BadReview(f"the judge agrees with the label on {trace_id}, or has not judged it")


def _review(judge_id: str, trace_id: str, verdict: str, why: str) -> JudgeReview:
    return {
        "judge_id": judge_id,
        "trace_id": trace_id,
        "verdict": verdict,
        "why": why,
        "ts": datetime.now(UTC).isoformat(),
    }


def _current_reviews(judge_id: str) -> dict[str, JudgeReview]:
    rows: list[JudgeReview] = read_jsonl(_reviews_path(judge_id))
    return {row["trace_id"]: row for row in rows}


def _reviews_path(judge_id: str) -> Path:
    return state_path("judge_reviews", f"{judge_id}.jsonl")
