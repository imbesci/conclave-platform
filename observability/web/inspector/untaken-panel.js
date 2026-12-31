import { ROLE_COLORS } from "../board/icons.js";
import { state } from "../state.js";
import { esc } from "../text/formatting.js";

export function renderUntakenPanel(el, sel, row) {
  const chosen =
    row.lanesHit.map((l) => state.lanes[l].name).join(", ") ||
    (row.role === "lead" ? "Final Response" : "Subagent Return");
  el.innerHTML = `
    <div class="inspector-head">
      <div class="inspector-title">
        <span class="badge">Path Not Taken</span>
        <span>Turn ${row.seqStart} · ${esc(state.lanes[sel.lane].name)}</span>
      </div>
      <span class="inspector-meta">Role: ${esc(row.role)}</span>
    </div>
    <p style="margin:0 0 12px;color:var(--fg-2);font-size:12px;line-height:1.5">
      On <strong>Turn ${row.seqStart}</strong>, <strong>${esc(state.lanes[sel.lane].full)}</strong> was available on the board but not invoked.
      Instead, <strong style="color:${ROLE_COLORS[row.role]}">${esc(row.role)}</strong> bounced to <strong>${esc(chosen)}</strong>.
    </p>
    ${row.turns[0]?.thinking ? `<div class="thinking-box"><div class="thinking-label">Model Reasoning</div>"${esc(row.turns[0].thinking)}"</div>` : ""}
  `;
}
