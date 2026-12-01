// Wiring filter changes, clicks and keyboard shortcuts.

import { renderConversation } from "./conversation.js";
import { renderAll } from "./frame.js";
import { $, flash } from "./helpers.js";
import { go, openNoteInRead, select, toggleList } from "./navigation.js";
import { act, currentTurnId, decideSuggestion, focusNoteBox, markNoFailure, removeNote, rewordNote, saveTurnNote, showSavedNote, showSuggestion } from "./note-actions.js";
import { hidePopover, openPopoverForSelection, savePopoverNote } from "./selection-popover.js";
import { loadAll } from "./server.js";
import { linkNote, saveLabels } from "./label-actions.js";
import { filterJudge, openDisagreement, pickJudge, pickVerdict, relabel, saveReview, setNoteKind, stepDisagreement, typeWhy } from "./judge-actions.js";
import { cancelBoundary, editBoundary, pickNearest, saveBoundary } from "./mode-actions.js";
import { renderSide } from "./side-panel.js";
import { remember, state } from "./state.js";
import { renderModes, showView } from "./views.js";

export function bindFilters() {
  $("search").addEventListener("input", (event) => {
    state.filters.search = event.target.value;
    renderAll();
  });
  [["batch", "batch"], ["role", "role"], ["action", "action"], ["tool", "tool"]].forEach(([id, key]) => {
    $(id).addEventListener("change", (event) => {
      state.filters[key] = event.target.value;
      renderAll();
    });
  });
  $("two-turns").addEventListener("click", () => {
    state.filters.twoTurns = !state.filters.twoTurns;
    renderAll();
  });
  ["unread", "suggested", "unlabeled"].forEach((key) => {
    $(key).addEventListener("click", () => {
      state.filters[key] = !state.filters[key];
      renderAll();
    });
  });
}

export function bindClicks() {
  document.querySelector(".tabs").addEventListener("click", (event) => {
    const tab = event.target.closest(".tab[data-view]");
    if (tab) showView(tab.dataset.view);
  });
  $("modes-search").addEventListener("input", (event) => {
    state.modesSearch = event.target.value;
    renderModes();
  });
  $("modes").addEventListener("click", (event) => {
    const toggle = event.target.closest('[data-action="toggle-notes"], [data-action="toggle-requirement"]');
    if (toggle) {
      const { mode, action } = toggle.dataset;
      const open = action === "toggle-notes" ? state.openModes : state.openRequirements;
      if (open.has(mode)) open.delete(mode);
      else open.add(mode);
      renderModes();
      return;
    }
    const button = event.target.closest('[data-action="open-note"]');
    if (button) openNoteInRead(button.dataset.trace, button.dataset.note);
    const boundary = event.target.closest('[data-action$="-boundary"]');
    if (boundary?.dataset.action === "edit-boundary") editBoundary(boundary.dataset.mode);
    if (boundary?.dataset.action === "cancel-boundary") cancelBoundary();
    if (boundary?.dataset.action === "save-boundary") saveBoundary(boundary.dataset.mode);
  });
  $("modes").addEventListener("change", (event) => {
    if (event.target.dataset.action === "pick-nearest") pickNearest(event.target);
  });
  bindJudge();
  $("list").addEventListener("click", (event) => {
    const row = event.target.closest("[data-id]");
    if (row) select(row.dataset.id);
  });
  $("hide-list").addEventListener("click", toggleList);
  $("show-list").addEventListener("click", toggleList);
  $("reload").addEventListener("click", () => act(() => loadAll(true), "Traces reloaded"));
  $("popover-save").addEventListener("click", savePopoverNote);
  $("popover-cancel").addEventListener("click", hidePopover);

  $("conversation").addEventListener("click", (event) => {
    const suggested = event.target.closest("mark[data-suggestion-id]");
    if (suggested) {
      showSuggestion(suggested.dataset.suggestionId);
      return;
    }
    const mark = event.target.closest("mark[data-note-id]");
    if (mark) {
      showSavedNote(mark.dataset.noteId);
      return;
    }
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const action = button.dataset.action;
    if (action === "previous") go(-1);
    if (action === "next") go(1);
    if (action === "toggle-prompt") {
      state.promptOpen = !state.promptOpen;
      renderConversation();
    }
    if (action === "toggle-answer") {
      const key = button.dataset.key;
      if (state.openAnswers.has(key)) state.openAnswers.delete(key);
      else state.openAnswers.add(key);
      renderAll();
    }
  });
  $("conversation").addEventListener("mouseup", () => setTimeout(openPopoverForSelection, 0));

  $("side").addEventListener("input", (event) => {
    const traceId = event.target.dataset?.draft;
    if (traceId) state.drafts[traceId] = event.target.value;
  });
  $("side").addEventListener("change", (event) => {
    const noteId = event.target.dataset?.linkPick;
    if (!noteId) return;
    state.labelLinkPick[noteId] = event.target.value;
    renderSide();
  });
  $("side").addEventListener("click", (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const { action } = button.dataset;
    const noteId = button.dataset.note;
    if (action === "go-to-note" && !event.target.closest("button")) {
      flash(document.querySelector(`mark[data-note-id="${CSS.escape(noteId)}"]`));
    }
    if (action === "go-to-suggestion" && !event.target.closest("button")) {
      flash(document.querySelector(`mark[data-suggestion-id="${CSS.escape(button.dataset.suggestion)}"]`));
    }
    if (action === "save-note") saveTurnNote(button.dataset.trace);
    if (action === "no-failure") markNoFailure(button.dataset.trace);
    if (action === "edit") {
      state.editingNoteId = noteId;
      renderSide();
      document.getElementById(`edit-${noteId}`)?.focus();
    }
    if (action === "cancel-edit") {
      state.editingNoteId = null;
      renderSide();
    }
    if (action === "save-edit") rewordNote(noteId);
    if (action === "remove") removeNote(noteId);
    if (action === "accept" || action === "reject") decideSuggestion(button.dataset.suggestion, action);
    if (action === "label-pick") {
      const { trace, mode, label } = button.dataset;
      state.labelDrafts[trace] = { ...state.labelDrafts[trace], [mode]: Number(label) };
      renderSide();
    }
    if (action === "label-turn") {
      state.labelTurn[state.selectedId] = Number(button.dataset.turn);
      renderSide();
    }
    if (action === "toggle-label-notes") {
      const { mode } = button.dataset;
      if (state.labelOpen.has(mode)) state.labelOpen.delete(mode);
      else state.labelOpen.add(mode);
      renderSide();
    }
    if (action === "save-labels") saveLabels(button.dataset.trace);
    if (action === "label-link") linkNote(noteId, button.dataset.trace);
    if (action === "toggle-rules") {
      state.rulesOpen = !state.rulesOpen;
      remember("rulesOpen", state.rulesOpen);
      renderSide();
    }
  });
}

function bindJudge() {
  $("judge-view").addEventListener("click", (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const { action } = button.dataset;
    if (action === "judge-filter") filterJudge(button.dataset.filter);
    if (action === "judge-open") openDisagreement(button.dataset.trace);
    if (action === "judge-step") stepDisagreement(Number(button.dataset.step));
    if (action === "judge-verdict") pickVerdict(button.dataset.verdict);
    if (action === "judge-save") saveReview(button.dataset.trace);
    if (action === "judge-relabel") relabel(button.dataset.trace);
    if (action === "judge-note-kind" && button.getAttribute("aria-pressed") !== "true") setNoteKind(button.dataset.note, button.dataset.kind);
    if (action === "toggle-answer") {
      const key = button.dataset.key;
      if (state.openAnswers.has(key)) state.openAnswers.delete(key);
      else state.openAnswers.add(key);
      renderAll();
    }
  });
  $("judge-view").addEventListener("change", (event) => {
    if (event.target.id === "judge-pick") pickJudge(event.target.value);
  });
  $("judge-view").addEventListener("input", (event) => {
    const traceId = event.target.dataset?.judgeWhy;
    if (traceId) typeWhy(traceId, event.target.value);
  });
}

export function bindKeys() {
  document.addEventListener("keydown", (event) => {
    if (event.metaKey || event.ctrlKey) return;
    // Some layouts (French Mac, for one) type "[" with Option, so only that
    // key accepts Alt; every other shortcut ignores modified presses.
    const isListKey = event.key === "[" || (event.code === "BracketLeft" && !event.altKey);
    if (event.altKey && !isListKey) return;
    if (event.key === "Escape" && !$("note-popover").hidden) {
      hidePopover();
      return;
    }
    const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
    if (typing) {
      if (event.key === "Escape") document.activeElement.blur();
      return;
    }
    if (state.view === "judge") {
      if (event.key === "ArrowRight") stepDisagreement(1);
      else if (event.key === "ArrowLeft") stepDisagreement(-1);
      else return;
      event.preventDefault();
      return;
    }
    if (event.key === "ArrowRight") go(1);
    else if (event.key === "ArrowLeft") go(-1);
    else if (isListKey) toggleList();
    else if (event.key === "n" || event.key === "N") {
      event.preventDefault();
      focusNoteBox();
    } else if (event.key === "f" || event.key === "F") markNoFailure(currentTurnId());
    else return;
    event.preventDefault();
  });
}
