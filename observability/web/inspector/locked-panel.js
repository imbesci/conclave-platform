import { SVG_ICONS } from "../board/icons.js";
import { state } from "../state.js";
import { esc } from "../text/formatting.js";

export function renderLockedPanel(el, task, sel) {
  const denies = (task.deniedLanes || {})[String(sel.lane)] || [];
  el.innerHTML = `
    <div class="inspector-head">
      <div class="inspector-title">
        <span class="badge warn">${SVG_ICONS.lock}Policy-Locked Lane</span>
        <span>${esc(state.lanes[sel.lane].full)}</span>
      </div>
      <span class="inspector-meta">Broker token_mint_log</span>
    </div>
    <div class="call-list">
      ${denies
        .map(
          (d) => `
        <div class="call-item err">
          <div class="call-top"><span class="call-name">${esc(d.tool)}</span><span class="badge warn">DENIED</span></div>
          <div class="call-res">${esc(d.reason)}</div>
        </div>`,
        )
        .join("")}
    </div>
  `;
}
