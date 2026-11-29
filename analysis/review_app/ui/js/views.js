// Switching between the page's tabs, and drawing the Failure modes tab.
// Read and Label share the conversation layout; only the side panel differs.
// Judge has its own three columns.

import { $, plural } from "./helpers.js";
import { renderJudge } from "./judge-view.js";
import { modesView } from "./modes-view.js";
import { renderAll } from "./frame.js";
import { remember, state } from "./state.js";

const VIEWS = ["read", "label", "modes", "judge"];

export function renderViews() {
  const view = VIEWS.includes(state.view) ? state.view : "read";
  document.querySelectorAll(".tab[data-view]").forEach((tab) => {
    const active = tab.dataset.view === view;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-pressed", String(active));
  });
  $("read-view").hidden = view === "modes" || view === "judge";
  $("modes-view").hidden = view !== "modes";
  $("judge-view").hidden = view !== "judge";
  renderModes();
  renderJudge();
}

export function renderModes() {
  $("modes-count").textContent = plural(state.modes.length, "mode");
  $("modes").innerHTML = modesView();
}

export function showView(view) {
  state.view = view;
  remember("view", view);
  renderAll();
}
