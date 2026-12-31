import { renderBoard } from "./board.js";
import { centerBoardOnLane } from "./centering.js";
import { buildRows } from "./rows.js";
import { renderInspector } from "../inspector/inspector.js";
import { syncMobileChrome } from "../shell/mobile.js";
import { state } from "../state.js";

export function stopAnim() {
  state.playing = false;
  if (state.animTimer) {
    clearTimeout(state.animTimer);
    state.animTimer = null;
  }
  state.rippleTarget = null;
}

export function playDrop() {
  if (state.view !== "single" || !state.activeTask) return;
  if (state.playing) {
    stopAnim();
    renderBoard();
    return;
  }
  const rows = buildRows(state.activeTask, state.foldLoops);
  if (!rows.length) return;
  state.playing = true;
  if (state.visibleStep === null || state.visibleStep >= rows.length) {
    state.visibleStep = 1;
  }

  function tick() {
    if (!state.playing) return;
    const r = rows[state.visibleStep - 1];
    const lane = r?.lanesHit[0] ?? -1;
    state.rippleTarget = { rowIdx: state.visibleStep - 1, lane };
    state.selected = { type: "peg", rowIdx: state.visibleStep - 1, lane };
    renderBoard();
    renderInspector();
    syncMobileChrome();
    centerBoardOnLane(lane);

    if (state.visibleStep >= rows.length) {
      state.playing = false;
      state.animTimer = setTimeout(() => {
        state.rippleTarget = null;
        state.visibleStep = null;
        renderBoard();
        syncMobileChrome();
      }, 650);
      return;
    }
    state.animTimer = setTimeout(() => {
      state.visibleStep += 1;
      tick();
    }, state.playSpeedMs);
  }
  tick();
}

export function stepTurn(delta) {
  if (state.view !== "single" || !state.activeTask) return;
  stopAnim();
  const rows = buildRows(state.activeTask, state.foldLoops);
  if (!rows.length) return;
  const cur = state.visibleStep === null ? (delta < 0 ? rows.length : 0) : state.visibleStep;
  state.visibleStep = Math.max(1, Math.min(rows.length, cur + delta));
  const r = rows[state.visibleStep - 1];
  state.selected = { type: "peg", rowIdx: state.visibleStep - 1, lane: r?.lanesHit[0] ?? -1 };
  renderBoard();
  renderInspector();
  syncMobileChrome();
  centerBoardOnLane(r?.lanesHit[0] ?? -1);
}
