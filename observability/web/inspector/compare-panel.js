import { state } from "../state.js";
import { esc, fmtCost, fmtTokens } from "../text/formatting.js";
import { callItem } from "./call-item.js";

export function renderComparePanel(el) {
  if (state.selected?.type === "compare_peg") {
    const { tag, task, row, lane } = state.selected;
    const calls = row.byLane.get(lane) || [];
    el.innerHTML = `
      <div class="inspector-head">
        <div class="inspector-title">
          <span class="badge" style="color:${tag === "A" ? "var(--chart-1)" : "var(--chart-4)"}">Run ${tag} · ${esc(task.taskId.slice(0, 12))}</span>
          <span>Turn ${row.seqStart} · ${esc(state.lanes[lane].name)}</span>
        </div>
        <span class="inspector-meta">${fmtTokens(row.tokens)} tok · ${fmtCost(row.cost)}</span>
      </div>
      <div class="call-list">
        ${calls.map(callItem).join("")}
      </div>
    `;
    return;
  }
  el.innerHTML = `<div class="empty-state">Click any <strong>A</strong> or <strong>B</strong> peg on the board to compare exact tool calls, arguments, and errors.</div>`;
}
