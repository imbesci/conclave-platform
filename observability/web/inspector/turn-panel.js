import { renderBoard } from "../board/board.js";
import { ROLE_COLORS, SVG_ICONS } from "../board/icons.js";
import { state } from "../state.js";
import { esc, fmtCost, fmtTokens } from "../text/formatting.js";
import { callItem } from "./call-item.js";
import { renderInspector } from "./inspector.js";

export function renderTurnPanel(el, task, rows, row, lane) {
  const calls = lane >= 0 && row.byLane.has(lane) ? row.byLane.get(lane) : row.turns.flatMap((t) => t.calls);
  const firstTurn = row.turns[0];

  el.innerHTML = `
    ${turnHeading(rows, row, lane, calls)}

    ${row.inTokens || row.cacheRead || row.outTokens ? tokenBar(row) : ""}

    ${firstTurn?.thinking ? `<div class="thinking-box"><div class="thinking-label">Model Reasoning</div>"${esc(firstTurn.thinking)}"</div>` : ""}

    ${calls.length > 0 ? callList(calls) : closingMessage(task, row)}

    ${untakenLanes(task, row)}
  `;

  document
    .getElementById("inspPrev")
    ?.addEventListener("click", () => showRow(rows, Math.max(0, row.rowIdx - 1)));
  document
    .getElementById("inspNext")
    ?.addEventListener("click", () => showRow(rows, Math.min(rows.length - 1, row.rowIdx + 1)));
  el.querySelectorAll("[data-cf-lane]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const lId = Number(btn.dataset.cfLane);
      const locked = Boolean((task.deniedLanes || {})[String(lId)]);
      state.selected = { type: locked ? "locked" : "unhit", rowIdx: row.rowIdx, lane: lId };
      renderBoard();
      renderInspector();
    });
  });
}

function showRow(rows, idx) {
  state.selected = { type: "peg", rowIdx: idx, lane: rows[idx]?.lanesHit[0] ?? -1 };
  renderBoard();
  renderInspector();
}

function turnHeading(rows, row, lane, calls) {
  const turnLabel = row.foldCount > 1 ? `Turns ${row.seqStart}–${row.seqEnd}` : `Turn ${row.seqStart}`;
  const laneTitle =
    lane >= 0 ? state.lanes[lane].name : row.role === "lead" ? "Final Response" : "Subagent Report";
  const firstTurn = row.turns[0];
  return `
    <div class="inspector-head">
      <div class="inspector-top-row">
        <div class="inspector-title">
          <span class="badge" style="color:${ROLE_COLORS[row.role]};border-color:color-mix(in srgb,${ROLE_COLORS[row.role]} 42%,transparent)">${esc(row.role)}</span>
          <span>${turnLabel} · ${esc(laneTitle)}</span>
          ${calls.some((c) => c.isError) ? `<span class="badge err">${calls.filter((c) => c.isError).length} err</span>` : ""}
        </div>
        <div class="stepper" style="height:24px">
          <button class="step-btn" id="inspPrev" ${row.rowIdx <= 0 ? "disabled" : ""} title="Previous turn">‹</button>
          <button class="step-btn" id="inspNext" ${row.rowIdx >= rows.length - 1 ? "disabled" : ""} title="Next turn">›</button>
        </div>
      </div>
      <span class="inspector-meta">${fmtTokens(row.tokens)} tok · ${fmtCost(row.cost)} · ${esc(firstTurn?.model || "")}</span>
    </div>
`;
}

function tokenBar(row) {
  const tSum = Math.max(1, (row.inTokens || 0) + (row.cacheRead || 0) + (row.outTokens || 0));
  const pIn = Math.round(((row.inTokens || 0) / tSum) * 100);
  const pCache = Math.round(((row.cacheRead || 0) / tSum) * 100);
  const pOut = Math.max(0, 100 - pIn - pCache);
  return `<div class="tok-bar-wrap">
    <div class="tok-bar">
      <div class="tok-seg-in" style="width:${pIn}%"></div>
      <div class="tok-seg-cache" style="width:${pCache}%"></div>
      <div class="tok-seg-out" style="width:${pOut}%"></div>
    </div>
    <div class="tok-legend">
      <span>In ${fmtTokens(row.inTokens)}</span>
      <span>Cache ${fmtTokens(row.cacheRead)} (${pCache}%)</span>
      <span>Out ${fmtTokens(row.outTokens)}</span>
    </div>
    </div>`;
}

function callList(calls) {
  return `<div class="call-list">
      ${calls.slice(0, 14).map(callItem).join("")}
      ${calls.length > 14 ? `<div style="font-size:11px;color:var(--muted)">+ ${calls.length - 14} more calls in this folded loop</div>` : ""}
    </div>`;
}

function closingMessage(task, row) {
  const firstTurn = row.turns[0];
  return `<div class="call-item">
    <div class="call-top">
      <span class="call-name">${row.role === "lead" ? "Assistant Response → Prize Slot" : "Subagent Findings Returned to Lead"}</span>
      <span class="badge ok">${esc(row.role === "lead" ? task.outcomeSlot : "merged")}</span>
    </div>
    <div class="call-res">${esc(firstTurn?.textPreview || task.finalPreview || "(completed)")}</div>
    </div>`;
}

function untakenLanes(task, row) {
  const notTaken = state.lanes.filter((l) => !row.lanesHit.includes(l.id));
  return `<div class="counterfactuals">
      <span class="cf-label">Not taken on this turn</span>
      ${notTaken
        .map((l) => {
          const locked = Boolean((task.deniedLanes || {})[String(l.id)]);
          return `<button class="cf-chip ${locked ? "locked" : ""}" data-cf-lane="${l.id}">${locked ? SVG_ICONS.lock : ""}${esc(l.name)}</button>`;
        })
        .join("")}
    </div>`;
}
