import { renderInspector } from "../../inspector/inspector.js";
import { openMobileSheet, syncMobileChrome } from "../../shell/mobile.js";
import { state } from "../../state.js";
import { esc, fmtCost, fmtTokens } from "../../text/formatting.js";
import { renderBoard } from "../board.js";
import { hideTooltip, showTooltip } from "../tooltip.js";

export function bindBoardEvents(task, rows) {
  bindPegs(rows);
  bindUntakenPegs(rows);
  bindLockedPegs(task);
  bindLaneHeaders(task);
  bindRowBands(rows);
}

function showSelection() {
  renderBoard();
  renderInspector();
  syncMobileChrome();
  openMobileSheet();
}

function bindPegs(rows) {
  document.querySelectorAll('[data-action="peg"]').forEach((el) => {
    const rIdx = Number(el.dataset.row);
    const lIdx = Number(el.dataset.lane);
    el.addEventListener("mouseenter", (evt) => {
      const r = rows[rIdx];
      const calls = r?.byLane.get(lIdx) || [];
      const errs = calls.filter((c) => c.isError).length;
      const uniqueTools = [...new Set(calls.map((c) => c.name))].slice(0, 3).join(", ");
      showTooltip(
        evt,
        `<div class="pt-head"><span>${r.foldCount > 1 ? `T${r.seqStart}–${r.seqEnd}` : `Turn ${r.seqStart}`} · ${esc(state.lanes[lIdx].name)}</span></div>
         <div class="pt-meta">${calls.length} call${calls.length === 1 ? "" : "s"}${errs ? ` · <span style="color:var(--destructive)">${errs} err</span>` : ""} · ${fmtTokens(r.tokens)} tok · ${fmtCost(r.cost)}</div>
         <div class="pt-tools">${esc(uniqueTools)}</div>`,
      );
    });
    el.addEventListener("mousemove", (evt) => {
      const tt = document.getElementById("pegTooltip");
      if (!tt.hidden) {
        const sr = document.querySelector(".board-stage").getBoundingClientRect();
        tt.style.left = `${Math.max(95, Math.min(sr.width - 95, evt.clientX - sr.left))}px`;
        tt.style.top = `${Math.max(46, evt.clientY - sr.top)}px`;
      }
    });
    el.addEventListener("mouseleave", hideTooltip);
    el.addEventListener("click", (e) => {
      e.stopPropagation();
      state.selected = { type: "peg", rowIdx: rIdx, lane: lIdx };
      showSelection();
    });
  });
}

function bindUntakenPegs(rows) {
  document.querySelectorAll('[data-action="unhit"]').forEach((el) => {
    const rIdx = Number(el.dataset.row);
    const lIdx = Number(el.dataset.lane);
    el.addEventListener("mouseenter", (evt) => {
      const r = rows[rIdx];
      showTooltip(
        evt,
        `<div class="pt-head"><span>Not taken · ${esc(state.lanes[lIdx].name)}</span></div>
         <div class="pt-meta">Available on Turn ${r.seqStart} — click for counterfactual</div>`,
      );
    });
    el.addEventListener("mouseleave", hideTooltip);
    el.addEventListener("click", (e) => {
      e.stopPropagation();
      state.selected = { type: "unhit", rowIdx: rIdx, lane: lIdx };
      showSelection();
    });
  });
}

function bindLockedPegs(task) {
  document.querySelectorAll('[data-action="locked"]').forEach((el) => {
    const rIdx = Number(el.dataset.row);
    const lIdx = Number(el.dataset.lane);
    el.addEventListener("mouseenter", (evt) => {
      const first = ((task.deniedLanes || {})[String(lIdx)] || [])[0];
      showTooltip(
        evt,
        `<div class="pt-head" style="color:var(--warning)"><span>Policy Locked · ${esc(state.lanes[lIdx].name)}</span></div>
         <div class="pt-meta">${esc(first?.reason || "Blocked by policy")}</div>`,
      );
    });
    el.addEventListener("mouseleave", hideTooltip);
    el.addEventListener("click", (e) => {
      e.stopPropagation();
      state.selected = { type: "locked", rowIdx: rIdx, lane: lIdx };
      showSelection();
    });
  });
}

function bindLaneHeaders(task) {
  document.querySelectorAll('[data-action="lane"]').forEach((el) => {
    el.addEventListener("click", () => {
      const lane = Number(el.dataset.lane);
      if ((task.deniedLanes || {})[String(lane)]) {
        state.selected = { type: "locked", rowIdx: 0, lane };
        showSelection();
      }
    });
  });
}

function bindRowBands(rows) {
  document.querySelectorAll('[data-action="row"]').forEach((el) => {
    el.addEventListener("click", () => {
      const rowIdx = Number(el.dataset.row);
      const r = rows[rowIdx];
      state.selected = { type: "peg", rowIdx, lane: r?.lanesHit[0] ?? -1 };
      showSelection();
    });
  });
}
