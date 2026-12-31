import { state } from "../../state.js";
import { LEFT_M, PLAY_W } from "../geometry.js";
import { defaultSelection } from "../rows.js";

export function layOutBoard(task, rows) {
  const colW = PLAY_W / state.lanes.length;
  const maxStep = rows.length;
  const curStep = state.visibleStep === null ? maxStep : Math.min(state.visibleStep, maxStep);
  const effectiveSel = state.selected || defaultSelection(rows);

  const laneCounts = Array(state.lanes.length).fill(0);
  for (const r of rows) {
    for (const [l, cs] of r.byLane.entries()) laneCounts[l] += cs.length;
  }

  const HEADER_H = 74;
  const HOPPER_H = 38;
  const ROW_H = rows.length > 24 ? 32 : rows.length > 13 ? 38 : 44;
  const BOARD_TOP = HEADER_H + HOPPER_H;
  const BOARD_H = rows.length * ROW_H + 22;
  const SLOT_TOP = BOARD_TOP + BOARD_H;
  const SLOT_H = 58;
  const TOTAL_H = SLOT_TOP + SLOT_H + 10;

  const rowY = (idx) => BOARD_TOP + 18 + idx * ROW_H;
  const maxRowTokens = Math.max(1, ...rows.map((r) => r.tokens));
  const midX = LEFT_M + PLAY_W / 2;

  return {
    task,
    rows,
    colW,
    maxStep,
    curStep,
    effectiveSel,
    laneCounts,
    HEADER_H,
    ROW_H,
    BOARD_TOP,
    BOARD_H,
    SLOT_TOP,
    SLOT_H,
    TOTAL_H,
    rowY,
    maxRowTokens,
    midX,
  };
}
