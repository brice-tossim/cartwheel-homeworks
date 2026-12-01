"""Tests for the review page's Judge tab (analysis/review_app/ui/js/judge-view.js).

Each test runs the page's own module in Node with a judge and its
disagreements in the page state, and reads the HTML the tab would show.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

JUDGE_VIEW = Path(__file__).resolve().parents[2] / "analysis/review_app/ui/js/judge-view.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node to run the page script")

JUDGE = {
    "judge_id": "m-v0",
    "mode": "m",
    "model": "gpt-4o-mini-2024-07-18",
    "split": "dev",
    "n": 5,
    "tp": 2, "fn": 1, "tn": 1, "fp": 1,
    "tpr": 0.6667, "tnr": 0.5,
    "tpr_interval": [0.2077, 0.9385], "tnr_interval": [0.0945, 0.9055],
    "disagreements": [
        {"trace_id": "p2aaaaaaaaaa", "human": "Pass", "judge": "Fail", "critique": "Asked for the order id."},
        {"trace_id": "f1bbbbbbbbbb", "human": "Fail", "judge": "Pass", "critique": "Used the <store> orders."},
    ],
}

CONVERSATIONS = [
    {
        "session_id": "s1", "role": "shopper", "user_id": "7", "store_id": None,
        "turns": [{"trace_id": "f1bbbbbbbbbb", "customer": "Where is my order?", "steps": [], "reply": "Delivered."}],
    }
]

_SCRIPT = """
const { state } = await import(new URL("state.js", process.argv[1]).href);
const view = await import(process.argv[1]);
const given = JSON.parse(process.argv[2]);
Object.assign(state, given);
console.log(JSON.stringify({
  list: view.judgeListHtml(),
  side: view.judgeSideHtml(),
  turn: view.judgeTurnHtml(),
  progress: view.judgeProgress(),
}));
"""


def _render(**given: object) -> dict[str, object]:
    base: dict[str, object] = {"judges": [JUDGE], "judgeReviews": [], "conversations": CONVERSATIONS}
    result = subprocess.run(
        ["node", "--input-type=module", "-e", _SCRIPT, JUDGE_VIEW.as_uri(), json.dumps({**base, **given})],
        capture_output=True, text=True, check=True,
    )
    rendered: dict[str, object] = json.loads(result.stdout)
    return rendered


def _text(rendered: dict[str, object], part: str) -> str:
    value = rendered[part]
    assert isinstance(value, str)
    return value


def test_the_list_shows_the_counts_on_each_human_label() -> None:
    listing = _text(_render(), "list")

    assert "2 of 3" in listing and "TPR 0.67" in listing
    assert "1 of 2" in listing and "TNR 0.50" in listing


def test_the_filters_count_each_kind_of_disagreement() -> None:
    listing = _text(_render(), "list")

    assert "All · 2" in listing
    assert "Judge said Fail · 1" in listing
    assert "Judge said Pass · 1" in listing


def test_a_filter_keeps_only_its_disagreements() -> None:
    listing = _text(_render(judgeFilter="judge_pass"), "list")

    assert "f1bbbbbb" in listing
    assert "p2aaaaaa" not in listing


def test_the_side_panel_names_the_kind_of_error_and_escapes_the_critique() -> None:
    side = _text(_render(judgeTrace="f1bbbbbbbbbb"), "side")

    assert "False pass" in side
    assert "Used the &lt;store&gt; orders." in side


def test_a_too_strict_judge_is_a_false_fail() -> None:
    side = _text(_render(judgeTrace="p2aaaaaaaaaa"), "side")

    assert "False fail" in side


def test_a_saved_review_is_shown_and_counted() -> None:
    review = {"judge_id": "m-v0", "trace_id": "f1bbbbbbbbbb", "verdict": "judge_wrong", "why": "Wrong store.", "ts": "t"}
    rendered = _render(judgeTrace="f1bbbbbbbbbb", judgeReviews=[review])

    assert "Wrong store." in _text(rendered, "side")
    assert "reviewed" in _text(rendered, "list")
    assert rendered["progress"] == [1, 2]


def test_the_judged_turn_is_drawn_from_its_conversation() -> None:
    turn = _text(_render(judgeTrace="f1bbbbbbbbbb"), "turn")

    assert "Where is my order?" in turn
    assert "Shopper" in turn


def test_a_turn_missing_from_the_loaded_conversations_says_so() -> None:
    turn = _text(_render(judgeTrace="p2aaaaaaaaaa"), "turn")

    assert "not among the loaded conversations" in turn


MODES = [{"name": "m", "note_ids": ["n1"], "close_negative_note_ids": ["n2"]}]


def _note(note_id: str, text: str, **extra: object) -> dict[str, object]:
    return {"id": note_id, "trace_id": "f1bbbbbbbbbb", "note": text, "quote": "Delivered.", "step": None, **extra}


def test_the_notes_this_mode_links_sit_beside_the_critique() -> None:
    notes = [_note("n1", "`m` is present: wrong store."), _note("n2", "A close call."), _note("n3", "Leaked policy id.")]
    side = _text(_render(judgeTrace="f1bbbbbbbbbb", modes=MODES, notes=notes), "side")

    assert "Your notes" in side
    assert "<code>m</code> is present: wrong store." in side
    assert "Close negative" in side and "A close call." in side
    assert "Leaked policy id." not in side
    assert side.index("Your notes") < side.index("Judge’s critique")


def test_a_removed_note_is_left_out() -> None:
    notes = [_note("n1", "Withdrawn.", removed_ts="t")]
    side = _text(_render(judgeTrace="f1bbbbbbbbbb", modes=MODES, notes=notes), "side")

    assert "Withdrawn." not in side
    assert "No note on this turn is linked to this mode" in side


def test_each_note_shows_what_it_counts_as() -> None:
    notes = [_note("n1", "Wrong store."), _note("n2", "A close call.")]
    side = _text(_render(judgeTrace="f1bbbbbbbbbb", modes=MODES, notes=notes), "side")

    assert side.count("Counts as") == 2
    assert 'data-note="n1" data-kind="failure" aria-pressed="true"' in side
    assert 'data-note="n1" data-kind="close_negative" aria-pressed="false"' in side
    assert 'data-note="n2" data-kind="close_negative" aria-pressed="true"' in side


def test_a_moved_note_says_it_was_saved_and_the_label_kept() -> None:
    notes = [_note("n1", "Wrong store.")]
    side = _text(_render(judgeTrace="f1bbbbbbbbbb", modes=MODES, notes=notes, judgeMovedNote="n1"), "side")

    assert "Saved to the mode. Your label on this turn didn’t change." in side


def test_no_judge_yet_says_so() -> None:
    listing = _text(_render(judges=[]), "list")

    assert "No judge has dev verdicts yet" in listing


def _with_critique(critique: str) -> dict[str, object]:
    disagreement = {"trace_id": "f1bbbbbbbbbb", "human": "Fail", "judge": "Pass", "critique": critique}
    return {**JUDGE, "disagreements": [disagreement]}


def test_a_critique_in_numbered_steps_shows_one_step_per_item() -> None:
    judge = _with_critique("1. The agent replied. 2. Copperline Tools is named. 3. Store id 14. 4. A <shopper> can list orders.")
    side = _text(_render(judges=[judge], judgeTrace="f1bbbbbbbbbb"), "side")

    assert "<li>The agent replied.</li>" in side
    assert "<li>Store id 14.</li>" in side
    assert "<li>A &lt;shopper&gt; can list orders.</li>" in side


def test_a_number_inside_a_step_does_not_start_a_new_one() -> None:
    judge = _with_critique("1. The agent replied. 2. Store id 4. 3. Pass.")
    side = _text(_render(judges=[judge], judgeTrace="f1bbbbbbbbbb"), "side")

    assert "<li>Store id 4.</li>" in side
    assert "<li>Pass.</li>" in side


def test_a_critique_without_steps_stays_a_paragraph() -> None:
    judge = _with_critique("Store 4 is in play, so the agent used its orders.")
    side = _text(_render(judges=[judge], judgeTrace="f1bbbbbbbbbb"), "side")

    assert "<li>" not in side
    assert "Store 4 is in play, so the agent used its orders." in side
