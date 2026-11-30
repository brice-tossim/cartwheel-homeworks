"""Tests for the Label tab's decisions panel (analysis/review_app/ui/js/label-panel.js).

Each final mode starts from a pre-filled decision: present when the mode lists
the turn among its traces, absent when the turn is one of its close negatives
or was marked "no failure observed", and otherwise absent but not checked yet.
A saved label wins over the pre-fill, and a click wins over both. The turn's
notes each mode links sit folded under it, and the notes no mode links
sit in their own block below the modes. Each test runs the page's own module in Node.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

LABEL_PANEL = Path(__file__).resolve().parents[2] / "analysis/review_app/ui/js/label-panel.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node to run the page script")

_SCRIPT = """
const { state } = await import(new URL("state.js", process.argv[1]).href);
const { labelPanel } = await import(process.argv[1]);
const given = JSON.parse(process.argv[2]);
state.modes = given.modes;
state.notes = given.notes;
state.labels = given.labels;
state.labelDrafts = given.drafts;
state.labelOpen = new Set(given.open);
state.labelTurn = given.turn;
state.labelLinkPick = given.pick ?? {};
state.labelLinked = given.linked ?? null;
console.log(labelPanel(given.conversation));
"""

MODES = [
    {"name": "no_reply", "definition": "The turn ends without any reply.", "example_trace_ids": ["t1"],
     "close_negative_trace_ids": [], "note_ids": ["n1"]},
    {"name": "date_errors", "definition": "The reply uses the wrong date.", "example_trace_ids": [],
     "close_negative_trace_ids": ["t1"], "note_ids": [], "close_negative_note_ids": ["n3"]},
    {"name": "too_much_detail", "definition": "The reply says more than needed.", "example_trace_ids": [],
     "close_negative_trace_ids": [], "note_ids": []},
]

NOTES = [
    {"id": "n1", "trace_id": "t1", "kind": "note", "quote": "Let me check", "step": 2, "note": "No reply after this."},
    {"id": "n2", "trace_id": "t2", "kind": "no_failure", "quote": None, "step": None, "note": "no failure observed"},
    {"id": "n3", "trace_id": "t1", "kind": "note", "quote": "Today is", "step": None,
     "note": "`date_errors` is a close negative here."},
    {"id": "n4", "trace_id": "t1", "kind": "note", "quote": "list_my_orders", "step": 1,
     "note": "Not sure which mode this is."},
]

ONE_TURN = {"session_id": "s1", "turns": [{"trace_id": "t1"}]}
TWO_TURNS = {"session_id": "s2", "turns": [{"trace_id": "t1"}, {"trace_id": "t2"}]}


def _panel(
    conversation: dict[str, object] = ONE_TURN,
    labels: list[dict[str, object]] | None = None,
    drafts: dict[str, dict[str, int]] | None = None,
    open_modes: tuple[str, ...] = (),
    turn: dict[str, int] | None = None,
    pick: dict[str, str] | None = None,
    linked: dict[str, str] | None = None,
) -> str:
    given = {
        "modes": MODES, "notes": NOTES, "labels": labels or [], "drafts": drafts or {},
        "open": list(open_modes), "turn": turn or {}, "conversation": conversation,
        "pick": pick or {}, "linked": linked,
    }
    result = subprocess.run(
        ["node", "--input-type=module", "-e", _SCRIPT, LABEL_PANEL.as_uri(), json.dumps(given)],
        capture_output=True, text=True, check=True,
    )
    return result.stdout


def _block(panel: str, mode: str) -> str:
    """The HTML of one mode's block in the panel."""
    match = re.search(rf'<div class="decision[^"]*" data-mode="{mode}">.*?<!-- /decision -->', panel, re.S)
    assert match, f"no block for {mode}"
    return match[0]


def _pressed(block: str) -> str:
    match = re.search(r'aria-pressed="true"[^>]*>(Present|Absent)<', block)
    return match[1] if match else ""


def test_a_mode_listing_the_turn_starts_present() -> None:
    block = _block(_panel(), "no_reply")

    assert _pressed(block) == "Present"
    assert "From your notes" in block


def test_a_close_negative_starts_absent() -> None:
    block = _block(_panel(), "date_errors")

    assert _pressed(block) == "Absent"
    assert "Close negative" in block


def test_a_turn_with_no_failure_starts_absent_for_every_mode() -> None:
    panel = _panel(TWO_TURNS, turn={"s2": 1})

    assert _pressed(_block(panel, "too_much_detail")) == "Absent"
    assert "No failure observed" not in panel


def test_a_mode_without_evidence_starts_absent_but_not_checked() -> None:
    block = _block(_panel(), "too_much_detail")

    assert _pressed(block) == "Absent"
    assert "Not checked yet" in block
    assert "is-unchecked" in block


def test_a_saved_label_wins_over_the_prefill() -> None:
    saved = [{"trace_id": "t1", "mode": "no_reply", "label": 0, "ts": "2026-11-02T00:00:00+00:00"}]

    block = _block(_panel(labels=saved), "no_reply")

    assert _pressed(block) == "Absent"
    assert "Saved" in block


def test_a_click_wins_and_counts_as_checked() -> None:
    block = _block(_panel(drafts={"t1": {"too_much_detail": 1}}), "too_much_detail")

    assert _pressed(block) == "Present"
    assert "is-unchecked" not in block
    assert "Not checked yet" not in block


def test_saving_waits_until_every_mode_is_checked() -> None:
    assert re.search(r"<button[^>]*disabled[^>]*>Save decisions", _panel())
    assert "2 of 3 checked" in _panel()

    ready = _panel(drafts={"t1": {"too_much_detail": 0}})
    assert "3 of 3 checked" in ready
    assert not re.search(r"<button[^>]*disabled[^>]*>Save decisions", ready)


def test_the_mode_notes_sit_folded_under_the_mode_without_a_count() -> None:
    block = _block(_panel(), "no_reply")

    assert 'data-action="toggle-label-notes" data-mode="no_reply" aria-expanded="false"' in block
    assert ">Notes<" in re.sub(r"\s+", "", block)
    assert "No reply after this." not in block


def test_an_unfolded_mode_shows_its_note_cards_from_read() -> None:
    block = _block(_panel(open_modes=("no_reply",)), "no_reply")

    assert 'data-note-card="n1"' in block
    assert "No reply after this." in block
    assert "“Let me check”" in block


def test_a_close_negative_shows_the_note_behind_it() -> None:
    block = _block(_panel(open_modes=("date_errors",)), "date_errors")

    assert 'data-note-card="n3"' in block
    assert "No reply after this." not in block


def test_a_mode_without_notes_on_the_turn_has_no_notes_button() -> None:
    block = _block(_panel(open_modes=("too_much_detail",)), "too_much_detail")

    assert "toggle-label-notes" not in block


def test_a_turn_without_notes_has_no_notes_button() -> None:
    panel = _panel(TWO_TURNS, turn={"s2": 1})

    assert "toggle-label-notes" not in panel


def test_a_two_turn_conversation_switches_turns() -> None:
    panel = _panel(TWO_TURNS, turn={"s2": 1})

    assert 'data-action="label-turn" data-turn="0" aria-pressed="false"' in panel
    assert 'data-action="label-turn" data-turn="1" aria-pressed="true"' in panel
    assert 'data-trace="t2"' in panel


def test_a_turn_not_reviewed_yet_offers_no_decisions() -> None:
    panel = _panel({"session_id": "s3", "turns": [{"trace_id": "t9"}]})

    assert "data-action=\"label-pick\"" not in panel
    assert "Save decisions" not in panel
    assert "Review this turn in Read first" in panel


def test_the_definition_shows_in_full_on_hover() -> None:
    block = _block(_panel(), "no_reply")

    assert 'data-full="The turn ends without any reply."' in block
    assert "title=" not in block


def _unlinked_block(panel: str) -> str:
    match = re.search(r'<div class="unlinked-notes".*?<!-- /unlinked-notes -->', panel, re.S)
    return match[0] if match else ""


def test_notes_no_mode_links_sit_in_their_own_block_below_the_modes() -> None:
    panel = _panel()
    block = _unlinked_block(panel)

    assert "Not linked to a mode · 1" in block
    assert 'data-note-card="n4"' in block
    assert 'data-note-card="n1"' not in block and 'data-note-card="n3"' not in block
    assert panel.index("unlinked-notes") > panel.rindex("<!-- /decision -->")
    assert panel.index("unlinked-notes") < panel.index("Save decisions")


def test_a_turn_whose_notes_are_all_linked_has_no_unlinked_block() -> None:
    assert "unlinked-notes" not in _panel(TWO_TURNS, turn={"s2": 1})


def _link_button(block: str) -> str:
    match = re.search(r'<button[^>]*data-action="label-link"[^>]*>Link</button>', block)
    assert match, "no Link button"
    return match[0]


def test_an_unlinked_note_offers_every_mode_to_link_it_to() -> None:
    block = _unlinked_block(_panel())

    assert 'data-link-pick="n4"' in block
    assert '<option value="">Choose a mode</option>' in block
    for mode in ("no_reply", "date_errors", "too_much_detail"):
        assert f'<option value="{mode}">{mode}</option>' in block
    assert "disabled" in _link_button(block)


def test_picking_a_mode_selects_it_and_enables_link() -> None:
    block = _unlinked_block(_panel(pick={"n4": "date_errors"}))

    assert '<option value="date_errors" selected>date_errors</option>' in block
    assert 'data-note="n4"' in _link_button(block)
    assert "disabled" not in _link_button(block)


def test_after_linking_the_turn_says_which_mode_got_the_note() -> None:
    panel = _panel(linked={"trace_id": "t1", "mode": "no_reply"})

    assert "Note linked to no_reply. Set its decision above if it changes." in panel
    assert panel.index("Note linked to") < panel.index("Save decisions")


def test_the_linked_message_stays_on_its_own_turn() -> None:
    panel = _panel(TWO_TURNS, turn={"s2": 1}, linked={"trace_id": "t1", "mode": "no_reply"})

    assert "Note linked to" not in panel
