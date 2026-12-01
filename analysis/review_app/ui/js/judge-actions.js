// What the Judge tab's controls do: pick a judge, filter, open a disagreement,
// save a review, and send a turn to the Label tab when the label is wrong.

import { renderAll } from "./frame.js";
import { $ } from "./helpers.js";
import { currentDisagreement, currentJudge, renderJudge, shownDisagreements } from "./judge-view.js";
import { select } from "./navigation.js";
import { act } from "./note-actions.js";
import { postJSON, refreshJudgeReviews } from "./server.js";
import { remember, state } from "./state.js";

export function pickJudge(judgeId) {
  state.judgeId = judgeId;
  remember("judgeId", judgeId);
  openDisagreement(null);
}

export function filterJudge(filter) {
  state.judgeFilter = filter;
  renderAll();
}

export function openDisagreement(traceId) {
  state.judgeTrace = traceId;
  state.judgeMovedNote = null;
  remember("judgeTrace", traceId);
  renderAll({ keepScroll: false });
  $("judge-turn").scrollTop = 0;
  $("judge-side").scrollTop = 0;
  document.querySelector(".judge-row.is-selected")?.scrollIntoView({ block: "nearest" });
}

export function stepDisagreement(step) {
  const shown = shownDisagreements();
  const next = shown[shown.indexOf(currentDisagreement()) + step];
  if (next) openDisagreement(next.trace_id);
}

export function pickVerdict(verdict) {
  const traceId = currentDisagreement()?.trace_id;
  if (!traceId) return;
  state.judgeDrafts[traceId] = { ...state.judgeDrafts[traceId], verdict };
  renderJudge();
}

export function typeWhy(traceId, why) {
  state.judgeDrafts[traceId] = { ...state.judgeDrafts[traceId], why };
  const save = document.querySelector('[data-action="judge-save"]');
  const verdict = state.judgeDrafts[traceId].verdict ?? state.judgeReviews.find((r) => r.trace_id === traceId)?.verdict;
  if (save) save.disabled = !(verdict && why.trim());
}

export async function saveReview(traceId) {
  const judge = currentJudge();
  const review = state.judgeReviews.find((r) => r.judge_id === judge.judge_id && r.trace_id === traceId);
  const draft = state.judgeDrafts[traceId] ?? {};
  const body = { trace_id: traceId, verdict: draft.verdict ?? review?.verdict, why: draft.why ?? review?.why ?? "" };
  let saved = false;
  await act(async () => {
    await postJSON(`/api/judges/${encodeURIComponent(judge.judge_id)}/reviews`, body);
    delete state.judgeDrafts[traceId];
    await refreshJudgeReviews();
    saved = true;
  }, "Review saved");
  if (saved) stepDisagreement(1);
}

// Count a note as a failure or a close negative of the judge's mode; the label stays as it is.
export async function setNoteKind(noteId, kind) {
  const name = currentJudge().mode;
  await act(async () => {
    const mode = await postJSON(`/api/modes/${encodeURIComponent(name)}/notes/${encodeURIComponent(noteId)}`, { kind });
    state.modes = state.modes.map((m) => (m.name === mode.name ? mode : m));
    state.judgeMovedNote = noteId;
  }, "Note moved");
  renderJudge();
}

// The label itself changes only in the Label tab, on that turn.
export function relabel(traceId) {
  const conversation = state.conversations.find((c) => c.turns.some((t) => t.trace_id === traceId));
  if (!conversation) return;
  state.labelTurn[conversation.session_id] = conversation.turns.findIndex((t) => t.trace_id === traceId);
  state.view = "label";
  remember("view", "label");
  select(conversation.session_id);
}
