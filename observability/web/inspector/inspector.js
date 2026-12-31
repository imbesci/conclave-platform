import { buildRows, defaultSelection } from "../board/rows.js";
import { state } from "../state.js";
import { esc } from "../text/formatting.js";
import { renderComparePanel } from "./compare-panel.js";
import { renderGaltonPanel } from "./galton-panel.js";
import { renderLockedPanel } from "./locked-panel.js";
import { renderLogsPanel } from "./logs-panel.js";
import { renderTurnPanel } from "./turn-panel.js";
import { renderUntakenPanel } from "./untaken-panel.js";

export function renderInspector() {
  const el = document.getElementById("inspectorBody");
  if (state.inspectorTab === "logs") renderLogsPanel(el);
  else if (state.view === "compare") renderComparePanel(el);
  else if (state.view === "galton") renderGaltonPanel(el);
  else renderRunPanel(el, state.activeTask);
}

function renderRunPanel(el, task) {
  if (!task) {
    el.innerHTML = `<div class="empty-state">Select a run to inspect its trajectory.</div>`;
    return;
  }
  const rows = buildRows(task, state.foldLoops);
  if (!rows.length) {
    el.innerHTML = `
      <div class="inspector-head">
        <div class="inspector-title"><span>${esc(task.taskId)}</span><span class="badge">${esc(task.status)}</span></div>
        <span class="inspector-meta">${esc(task.spaceName)} (${esc(task.spaceId || "")})</span>
      </div>
      <div class="empty-state" style="padding:12px 0">No Pi Durable turns recorded for this task.</div>
    `;
    return;
  }
  const sel = state.selected || defaultSelection(rows);
  if (sel.type === "locked") {
    renderLockedPanel(el, task, sel);
    return;
  }
  const row = rows[sel.rowIdx] || rows[0];
  if (sel.type === "unhit") renderUntakenPanel(el, sel, row);
  else renderTurnPanel(el, task, rows, row, sel.lane);
}
