import { state } from "../state.js";

export const W = 744;

export const LEFT_M = 48;

export const RIGHT_M = 66;

export const PLAY_W = W - LEFT_M - RIGHT_M;

export function laneX(i) {
  const colW = PLAY_W / Math.max(1, state.lanes.length);
  return LEFT_M + colW * (i + 0.5);
}

export function slotX(slotId) {
  const idx = Math.max(
    0,
    state.slots.findIndex((s) => s.id === slotId),
  );
  const sw = PLAY_W / Math.max(1, state.slots.length);
  return LEFT_M + sw * (idx + 0.5);
}

export function bezierArc(x1, y1, x2, y2) {
  const dy = y2 - y1;
  const c1y = y1 + dy * 0.46;
  const c2y = y2 - dy * 0.42;
  const dx = Math.abs(x2 - x1) < 1 ? 11 : 0;
  return `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1 + dx).toFixed(1)} ${c1y.toFixed(1)}, ${(x2 - dx).toFixed(1)} ${c2y.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
}
