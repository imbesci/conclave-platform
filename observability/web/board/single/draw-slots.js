import { state } from "../../state.js";
import { esc } from "../../text/formatting.js";
import { LEFT_M, PLAY_W } from "../geometry.js";
import { SLOT_COLORS } from "../icons.js";

export function drawSlots(board) {
  const { maxStep, curStep, SLOT_TOP, SLOT_H, task } = board;
  let svg = "";
  const sw = PLAY_W / state.slots.length;
  const landed = curStep >= maxStep;
  for (let s = 0; s < state.slots.length; s++) {
    const sl = state.slots[s];
    const sc = SLOT_COLORS[sl.id] || "var(--primary)";
    const x0 = LEFT_M + s * sw;
    const cx = x0 + sw / 2;
    const isHitSlot = landed && sl.id === task.outcomeSlot;

    svg += `<line x1="${x0}" y1="${SLOT_TOP - 3}" x2="${x0}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" stroke-linecap="round" />`;
    if (s === state.slots.length - 1) {
      svg += `<line x1="${x0 + sw}" y1="${SLOT_TOP - 3}" x2="${x0 + sw}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" stroke-linecap="round" />`;
    }
    svg += `<rect x="${x0 + 4}" y="${SLOT_TOP + 3}" width="${sw - 8}" height="${SLOT_H - 6}" rx="8"
      fill="${isHitSlot ? `color-mix(in srgb, ${sc} 16%, var(--board-bg))` : "var(--bg-subtle)"}"
      stroke="${isHitSlot ? sc : "var(--border)"}" stroke-width="${isHitSlot ? 1.8 : 0.9}" />`;
    if (isHitSlot) {
      svg += `<circle cx="${cx}" cy="${SLOT_TOP + 17}" r="6.8" fill="${sc}" stroke="var(--surface)" stroke-width="1.8" filter="url(#puckGlow)" />`;
    }
    svg += `<text x="${cx}" y="${SLOT_TOP + (isHitSlot ? 36 : 29)}" text-anchor="middle" font-size="9.5" font-weight="${isHitSlot ? "700" : "600"}" fill="${isHitSlot ? "var(--fg)" : "var(--muted)"}">${esc(sl.label)}</text>`;
    svg += `<text x="${cx}" y="${SLOT_TOP + (isHitSlot ? 47 : 41)}" text-anchor="middle" font-size="8" fill="var(--muted)">${esc(sl.sub)}</text>`;
  }
  return svg;
}
