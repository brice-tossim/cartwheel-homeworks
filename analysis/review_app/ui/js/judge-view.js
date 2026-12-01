// The Judge tab: a judge's dev verdicts against your labels, one disagreement
// at a time. The list sits on the left, the judged turn in the middle, and the
// two verdicts, the judge's critique and your review on the right.
//
// Pass is the positive class: a "false pass" is a judge that missed a failure
// you saw, a "false fail" is a judge stricter than you.

import { callerLine, turnCard } from "./conversation.js";
import { $, esc, shortId } from "./helpers.js";
import { ICON_CHECK, ICON_LEFT, ICON_RIGHT } from "./icons.js";
import { liveNotes } from "./lookups.js";
import { inline } from "./markdown.js";
import { state } from "./state.js";

const FILTERS = [
  ["all", "All", () => true],
  ["judge_fail", "Judge said Fail", (d) => d.judge === "Fail"],
  ["judge_pass", "Judge said Pass", (d) => d.judge === "Pass"],
];

export function renderJudge() {
  $("judge-list").innerHTML = judgeListHtml();
  $("judge-turn").innerHTML = judgeTurnHtml();
  $("judge-side").innerHTML = judgeSideHtml();
}

export const currentJudge = () => state.judges.find((j) => j.judge_id === state.judgeId) ?? state.judges[0] ?? null;

export function shownDisagreements() {
  const judge = currentJudge();
  const keep = (FILTERS.find(([key]) => key === state.judgeFilter) ?? FILTERS[0])[2];
  return judge ? judge.disagreements.filter(keep) : [];
}

// The open disagreement: the one picked if the filter keeps it, else the first shown.
export function currentDisagreement() {
  const shown = shownDisagreements();
  return shown.find((d) => d.trace_id === state.judgeTrace) ?? shown[0] ?? null;
}

export const reviewOf = (traceId) => state.judgeReviews.find(
  (r) => r.judge_id === currentJudge()?.judge_id && r.trace_id === traceId,
) ?? null;

// [reviewed, disagreements] for the open judge, for the top bar.
export function judgeProgress() {
  const judge = currentJudge();
  if (!judge) return [0, 0];
  return [judge.disagreements.filter((d) => reviewOf(d.trace_id)).length, judge.disagreements.length];
}

export function judgeListHtml() {
  const judge = currentJudge();
  if (!judge) return '<p class="empty">No judge has dev verdicts yet. Run one on the dev split, then reload.</p>';
  const open = currentDisagreement();
  const shown = shownDisagreements();
  return `${judgePicker(judge)}
    ${rateCards(judge)}
    <div class="pills" role="group" aria-label="Show">${FILTERS.map(([key, label, keep]) => filterPill(judge, key, label, keep)).join("")}</div>
    <ul class="judge-rows">${shown.map((d) => disagreementRow(d, d === open)).join("")}</ul>`;
}

function judgePicker(judge) {
  const options = state.judges.map((j) => `<option value="${esc(j.judge_id)}"${j === judge ? " selected" : ""}>${esc(j.judge_id)} · ${esc(j.split)}</option>`).join("");
  return `<div class="field">
    <label for="judge-pick" class="label">Judge</label>
    <select id="judge-pick" class="input mono">${options}</select>
    <span class="muted judge-model">${esc(judge.model)} · ${judge.n} turns judged</span>
  </div>`;
}

function rateCards(judge) {
  return `<div class="field-grid">
    ${rateCard("Your Pass turns", judge.tp, judge.tp + judge.fn, "TPR", judge.tpr, judge.tpr_interval)}
    ${rateCard("Your Fail turns", judge.tn, judge.tn + judge.fp, "TNR", judge.tnr, judge.tnr_interval)}
  </div>`;
}

function rateCard(title, agreed, total, name, rate, interval) {
  const [low, high] = interval ?? [];
  const range = low == null || high == null ? "" : ` · ${low.toFixed(2)}–${high.toFixed(2)}`;
  return `<div class="card rate-card">
    <span class="muted">${title}</span>
    <strong>${agreed} of ${total}</strong>
    <span class="rate">${name} ${rate.toFixed(2)}${range}</span>
  </div>`;
}

function filterPill(judge, key, label, keep) {
  const pressed = (state.judgeFilter ?? "all") === key;
  return `<button type="button" class="pill" data-action="judge-filter" data-filter="${key}" aria-pressed="${pressed}">${label} · ${judge.disagreements.filter(keep).length}</button>`;
}

function disagreementRow(d, isOpen) {
  const conversation = conversationOf(d.trace_id);
  const who = conversation ? callerLine(conversation) : "Not loaded";
  return `<li><button type="button" class="row-button judge-row${isOpen ? " is-selected" : ""}" data-action="judge-open" data-trace="${esc(d.trace_id)}"${isOpen ? ' aria-current="true"' : ""}>
    <span class="judge-row-top"><code>${esc(shortId(d.trace_id))}</code>${reviewOf(d.trace_id) ? `<span class="reviewed">${ICON_CHECK}reviewed</span>` : ""}</span>
    <span class="muted">${esc(who)}</span>
    <span><span class="muted">You </span><strong>${d.human}</strong><span class="muted"> · Judge </span><strong>${d.judge}</strong></span>
  </button></li>`;
}

const conversationOf = (traceId) => state.conversations.find((c) => c.turns.some((t) => t.trace_id === traceId)) ?? null;

export function judgeTurnHtml() {
  const d = currentDisagreement();
  if (!d) return '<p class="empty">No disagreement to show.</p>';
  const conversation = conversationOf(d.trace_id);
  if (!conversation) {
    return `<p class="empty">Turn <code>${esc(shortId(d.trace_id))}</code> is not among the loaded conversations. Reload the traces, or check the batch it came from.</p>`;
  }
  const index = conversation.turns.findIndex((t) => t.trace_id === d.trace_id);
  return `<div class="conversation-inner">
    ${judgeWhoCard(conversation, d)}
    ${turnCard(conversation, conversation.turns[index], index)}
  </div>`;
}

function judgeWhoCard(conversation, d) {
  const shown = shownDisagreements();
  const at = shown.indexOf(d);
  return `<section class="card who" aria-label="Who is asking">
    <div class="who-top">
      <div>
        <span class="label">Who is asking</span>
        <h1>${esc(callerLine(conversation))}</h1>
      </div>
      <div class="nav">
        <button type="button" class="icon-button" data-action="judge-step" data-step="-1" aria-label="Previous disagreement"${at <= 0 ? " disabled" : ""}>${ICON_LEFT}</button>
        <span>${at + 1} of ${shown.length}</span>
        <button type="button" class="icon-button" data-action="judge-step" data-step="1" aria-label="Next disagreement"${at >= shown.length - 1 ? " disabled" : ""}>${ICON_RIGHT}</button>
      </div>
    </div>
    <div class="who-meta">
      <span>trace ${esc(shortId(d.trace_id))}</span>
      <span>session ${esc(shortId(conversation.session_id))}</span>
      ${conversation.turns.length > 1 ? '<span>earlier turns are the judge\'s context</span>' : ""}
    </div>
  </section>`;
}

export function judgeSideHtml() {
  const d = currentDisagreement();
  if (!d) return "";
  return verdictsCard(d) + notesCard(d) + critiqueCard(d) + reviewCard(d);
}

// Your notes on the turn that the judge's mode links, as a note or a close negative.
function notesCard(d) {
  const name = currentJudge().mode;
  const mode = state.modes.find((m) => m.name === name);
  const linked = new Set(mode?.note_ids ?? []);
  const negative = new Set(mode?.close_negative_note_ids ?? []);
  const notes = liveNotes(d.trace_id).filter((n) => linked.has(n.id) || negative.has(n.id));
  const body = notes.length
    ? notes.map((n) => modeNote(n, negative.has(n.id) && !linked.has(n.id))).join("")
    : '<p class="muted judge-notes-empty">No note on this turn is linked to this mode.</p>';
  return `<section class="card side-card" aria-labelledby="your-notes-title">
    <div class="side-head">
      <h2 id="your-notes-title">Your notes</h2>
      <code class="judge-notes-mode">${esc(name)}</code>
    </div>
    ${body}
  </section>`;
}

function modeNote(note, isNegative) {
  const where = note.quote ? (note.step ? `on step ${note.step}` : "on the selected text") : "on the whole turn";
  return `<figure class="note judge-note${isNegative ? " is-negative" : ""}">
    <span class="note-where">${isNegative ? "Close negative" : "Linked to this mode"} · ${where}</span>
    ${note.quote ? `<blockquote>“${inline(note.quote)}”</blockquote>` : ""}
    <p class="note-text">${inline(note.note)}</p>
    <div class="row judge-note-kind" role="group" aria-label="This note counts as">
      <span class="muted">Counts as</span>
      ${kindChoice(note.id, "failure", "A failure", !isNegative)}
      ${kindChoice(note.id, "close_negative", "A close negative", isNegative)}
    </div>
    ${state.judgeMovedNote === note.id ? '<p class="muted judge-note-saved">Saved to the mode. Your label on this turn didn’t change.</p>' : ""}
  </figure>`;
}

function kindChoice(noteId, kind, label, pressed) {
  return `<button type="button" class="button small" data-action="judge-note-kind" data-note="${esc(noteId)}" data-kind="${kind}" aria-pressed="${pressed}">${label}</button>`;
}

function verdictsCard(d) {
  const kind = d.judge === "Pass"
    ? "<strong>False pass</strong> · the judge missed a failure you saw."
    : "<strong>False fail</strong> · the judge failed a turn you passed.";
  return `<section class="card side-card" aria-labelledby="verdicts-title">
    <h2 id="verdicts-title">Verdicts</h2>
    <dl class="verdicts">
      ${verdictBox("Your label", d.human)}
      ${verdictBox("Judge", d.judge)}
    </dl>
    <p class="verdict-kind">${kind}</p>
  </section>`;
}

function verdictBox(title, verdict) {
  return `<div class="verdict ${verdict === "Pass" ? "pass" : "fail"}"><dt>${title}</dt><dd>${verdict}</dd></div>`;
}

function critiqueCard(d) {
  return `<section class="card side-card" aria-labelledby="critique-title">
    <h2 id="critique-title">Judge’s critique</h2>
    ${critiqueBody(d.critique)}
  </section>`;
}

function critiqueBody(critique) {
  if (!critique) return '<p class="critique"><span class="muted">The judge left no critique for this turn.</span></p>';
  const steps = numberedSteps(critique);
  if (steps.length < 2) return `<p class="critique">${esc(critique)}</p>`;
  return `<ol class="critique-steps">${steps.map((step) => `<li>${esc(step)}</li>`).join("")}</ol>`;
}

// "1. … 2. …" on one line → its steps. A step marker is the next number in
// sequence at the start or after a sentence end, so "Store id 4. 4. A shopper"
// splits only before the second 4.
function numberedSteps(critique) {
  const text = critique.trim();
  const starts = [];
  let next = 1;
  for (const match of text.matchAll(/(?:^|(?<=[.!?:]\s+)|(?<=\n\s*))(\d+)\.\s/g)) {
    if (Number(match[1]) !== next) continue;
    starts.push({ at: match.index, body: match.index + match[0].length });
    next += 1;
  }
  if (!starts.length || starts[0].at !== 0) return [];
  return starts.map((start, i) => text.slice(start.body, starts[i + 1]?.at ?? text.length).trim());
}

function reviewCard(d) {
  const saved = reviewOf(d.trace_id);
  const draft = state.judgeDrafts[d.trace_id] ?? {};
  const verdict = draft.verdict ?? saved?.verdict ?? null;
  const why = draft.why ?? saved?.why ?? "";
  return `<section class="card side-card" aria-labelledby="review-title">
    <div class="side-head">
      <h2 id="review-title">Your review</h2>
      ${saved ? `<span class="badge clean">Saved</span>` : ""}
    </div>
    <div class="row" role="group" aria-label="Who is right">
      ${choice("judge_wrong", "The judge is wrong", verdict)}
      ${choice("label_wrong", "My label is wrong", verdict)}
    </div>
    ${verdict === "label_wrong" ? `<p class="label-hint">Your label stays as it is here. <button type="button" class="link-button" data-action="judge-relabel" data-trace="${esc(d.trace_id)}">Change it in the Label tab</button></p>` : ""}
    <div class="field">
      <label for="judge-why" class="label">Why</label>
      <textarea id="judge-why" class="input" rows="4" data-judge-why="${esc(d.trace_id)}">${esc(why)}</textarea>
    </div>
    <div class="row judge-save">
      <button type="button" class="button primary" data-action="judge-save" data-trace="${esc(d.trace_id)}"${verdict && why.trim() ? "" : " disabled"}>Save and next</button>
    </div>
  </section>`;
}

function choice(value, label, current) {
  return `<button type="button" class="button" data-action="judge-verdict" data-verdict="${value}" aria-pressed="${current === value}">${label}</button>`;
}
