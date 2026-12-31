import { state } from "../state.js";
import { esc } from "../text/formatting.js";

export function renderGaltonPanel(el) {
  if (state.selected?.type === "galton_cell") {
    const { bandName, lane, cell } = state.selected;
    const tools = Object.entries(cell.tools || {}).sort((a, b) => b[1] - a[1]);
    el.innerHTML = `
      <div class="inspector-head">
        <div class="inspector-title">
          <span>${esc(bandName)} · ${esc(state.lanes[lane].name)}</span>
          <span class="badge">${cell.calls} calls · ${cell.tasks.length} runs</span>
          ${cell.errors ? `<span class="badge err">${cell.errors} errors</span>` : ""}
        </div>
      </div>
      <div class="call-list">
        ${tools
          .map(
            ([name, cnt]) => `
          <div class="call-item">
            <div class="call-top"><span class="call-name">${esc(name)}</span><span class="badge">${cnt}×</span></div>
          </div>`,
          )
          .join("")}
      </div>
    `;
    return;
  }
  el.innerHTML = `<div class="empty-state">Click any heat-scaled peg to see which tools drove traffic during that phase.</div>`;
}
