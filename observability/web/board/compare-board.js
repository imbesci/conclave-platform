import { LEFT_M, PLAY_W, W, bezierArc, laneX, slotX } from "./geometry.js";
import { LANE_ICON_PATHS, SLOT_COLORS } from "./icons.js";
import { buildRows } from "./rows.js";
import { hideTooltip } from "./tooltip.js";
import { renderInspector } from "../inspector/inspector.js";
import { openMobileSheet, syncMobileChrome } from "../shell/mobile.js";
import { state } from "../state.js";
import { esc } from "../text/formatting.js";

export function renderCompareBoard() {
  hideTooltip();
  if (!state.comparePair) return;
  const { a, b } = state.comparePair;
  const rowsA = buildRows(a, state.foldLoops);
  const rowsB = buildRows(b, state.foldLoops);
  const maxRows = Math.max(1, rowsA.length, rowsB.length);
  const colW = PLAY_W / state.lanes.length;

  document.getElementById("btnPlay").disabled = true;
  document.getElementById("btnPrev").disabled = true;
  document.getElementById("btnNext").disabled = true;
  document.getElementById("btnAll").disabled = true;
  document.getElementById("btnFold").disabled = false;
  document.getElementById("btnFold").classList.toggle("toggled", state.foldLoops);
  document.getElementById("stepLabel").textContent = "Overlay";

  const HEADER_H = 68;
  const HOPPER_H = 34;
  const ROW_H = maxRows > 18 ? 34 : 42;
  const BOARD_TOP = HEADER_H + HOPPER_H;
  const BOARD_H = maxRows * ROW_H + 18;
  const SLOT_TOP = BOARD_TOP + BOARD_H;
  const SLOT_H = 58;
  const TOTAL_H = SLOT_TOP + SLOT_H + 10;
  const rowY = (idx) => BOARD_TOP + 18 + idx * ROW_H;
  const midX = LEFT_M + PLAY_W / 2;

  let svg = `<svg class="plinko" viewBox="0 0 ${W} ${TOTAL_H}" xmlns="http://www.w3.org/2000/svg">`;
  svg += `<defs><pattern id="lockHatchC" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="8" stroke="var(--warning)" stroke-opacity="0.16" stroke-width="2" /></pattern></defs>`;
  svg += `<rect x="${LEFT_M}" y="${BOARD_TOP - 4}" width="${PLAY_W}" height="${BOARD_H + 4}" rx="10" fill="var(--board-bg)" stroke="var(--border-strong)" stroke-width="1" />`;

  for (let c = 0; c < state.lanes.length; c++) {
    const x0 = LEFT_M + c * colW;
    const cx = laneX(c);
    const isLocked = Boolean((a.deniedLanes || {})[String(c)] || (b.deniedLanes || {})[String(c)]);
    if (isLocked)
      svg += `<rect x="${x0 + 3}" y="${BOARD_TOP}" width="${colW - 6}" height="${BOARD_H - 2}" rx="5" fill="url(#lockHatchC)" stroke="var(--warning)" stroke-opacity="0.28" stroke-dasharray="3 3" />`;
    if (c > 0)
      svg += `<line x1="${x0}" y1="${BOARD_TOP + 2}" x2="${x0}" y2="${SLOT_TOP}" stroke="var(--border)" stroke-width="0.75" />`;
    const headFill = isLocked ? "var(--warning)" : "var(--muted)";
    svg += `<g transform="translate(${cx - 7}, 9) scale(0.875)" fill="none" stroke="${headFill}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${LANE_ICON_PATHS[c] || ""}</g>`;
    svg += `<text x="${cx}" y="35" text-anchor="middle" font-size="9.2" font-weight="600" fill="${headFill}">${esc(state.lanes[c].short[0])}</text>`;
    svg += `<text x="${cx}" y="46" text-anchor="middle" font-size="9.2" font-weight="600" fill="${headFill}">${esc(state.lanes[c].short[1])}</text>`;
    if (isLocked)
      svg += `<text x="${cx}" y="58" text-anchor="middle" font-family="var(--font-mono)" font-size="7.6" font-weight="700" fill="var(--warning)">LOCKED</text>`;
  }

  for (let i = 0; i < maxRows; i++) {
    const y = rowY(i);
    svg += `<text x="${LEFT_M - 9}" y="${y + 3}" text-anchor="end" font-family="var(--font-mono)" font-size="9.5" fill="var(--muted)">R${i + 1}</text>`;
    for (let c = 0; c < state.lanes.length; c++) {
      svg += `<circle cx="${laneX(c)}" cy="${y}" r="2.5" fill="var(--muted)" fill-opacity="0.26" />`;
    }
  }

  function drawOverlay(rows, task, color, xOff, tag) {
    let prev = [{ x: midX + xOff, y: HEADER_H + 14 }];
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      const y = rowY(i);
      if (r.isFinal && r.role !== "lead") continue;
      const targets = r.isFinal
        ? [{ x: slotX(task.outcomeSlot) + xOff, y: SLOT_TOP + 17 }]
        : r.lanesHit.map((l) => ({ x: laneX(l) + xOff, y, lane: l, calls: r.byLane.get(l) }));
      const sCenter = { x: prev.reduce((s, p) => s + p.x, 0) / prev.length, y: prev[0].y };
      for (const t of targets) {
        svg += `<path d="${bezierArc(sCenter.x, sCenter.y, t.x, t.y)}" fill="none" stroke="${color}" stroke-width="2.2" stroke-opacity="0.82" stroke-linecap="round" />`;
      }
      for (const t of targets) {
        if (t.lane === undefined) continue;
        const errs = t.calls.filter((c) => c.isError).length;
        svg += `<g class="peg-hit" data-action="cmp" data-tag="${tag}" data-row="${i}" data-lane="${t.lane}">`;
        if (errs > 0)
          svg += `<circle cx="${t.x}" cy="${t.y}" r="9.8" fill="none" stroke="var(--destructive)" stroke-width="2" />`;
        svg += `<circle class="peg-core" cx="${t.x}" cy="${t.y}" r="7" fill="${color}" stroke="var(--board-bg)" stroke-width="1.6" />`;
        svg += `<text x="${t.x}" y="${t.y + 2.8}" text-anchor="middle" font-family="var(--font-mono)" font-size="7.5" font-weight="700" fill="#ffffff">${t.calls.length > 1 ? t.calls.length : tag}</text>`;
        svg += `</g>`;
      }
      if (!r.isFinal) prev = targets;
    }
    const hasLeadFinal = rows.some((r) => r.role === "lead" && r.isFinal);
    if (!hasLeadFinal && prev.length) {
      svg += `<path d="${bezierArc(prev[0].x, prev[0].y, slotX(task.outcomeSlot) + xOff, SLOT_TOP + 17)}" fill="none" stroke="${color}" stroke-width="2" stroke-dasharray="4 3" stroke-opacity="0.75" />`;
    }
  }

  drawOverlay(rowsA, a, "var(--chart-1)", -7.5, "A");
  drawOverlay(rowsB, b, "var(--chart-4)", +7.5, "B");

  svg += `<circle cx="${midX - 10}" cy="${HEADER_H + 14}" r="7.5" fill="var(--chart-1)" stroke="var(--surface)" stroke-width="1.8" />`;
  svg += `<text x="${midX - 10}" y="${HEADER_H + 17}" text-anchor="middle" font-family="var(--font-mono)" font-size="8" font-weight="700" fill="#ffffff">A</text>`;
  svg += `<circle cx="${midX + 10}" cy="${HEADER_H + 14}" r="7.5" fill="var(--chart-4)" stroke="var(--surface)" stroke-width="1.8" />`;
  svg += `<text x="${midX + 10}" y="${HEADER_H + 17}" text-anchor="middle" font-family="var(--font-mono)" font-size="8" font-weight="700" fill="#ffffff">B</text>`;

  const sw = PLAY_W / state.slots.length;
  for (let s = 0; s < state.slots.length; s++) {
    const sl = state.slots[s];
    const sc = SLOT_COLORS[sl.id] || "var(--primary)";
    const x0 = LEFT_M + s * sw;
    const cx = x0 + sw / 2;
    const hitA = a.outcomeSlot === sl.id;
    const hitB = b.outcomeSlot === sl.id;
    const hit = hitA || hitB;
    svg += `<line x1="${x0}" y1="${SLOT_TOP - 3}" x2="${x0}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" />`;
    if (s === state.slots.length - 1)
      svg += `<line x1="${x0 + sw}" y1="${SLOT_TOP - 3}" x2="${x0 + sw}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" />`;
    svg += `<rect x="${x0 + 4}" y="${SLOT_TOP + 3}" width="${sw - 8}" height="${SLOT_H - 6}" rx="8" fill="${hit ? `color-mix(in srgb, ${sc} 16%, var(--board-bg))` : "var(--bg-subtle)"}" stroke="${hit ? sc : "var(--border)"}" stroke-width="${hit ? 1.8 : 0.9}" />`;
    if (hitA && hitB) {
      svg += `<circle cx="${cx - 8}" cy="${SLOT_TOP + 17}" r="6" fill="var(--chart-1)" stroke="var(--surface)" stroke-width="1.5" />`;
      svg += `<circle cx="${cx + 8}" cy="${SLOT_TOP + 17}" r="6" fill="var(--chart-4)" stroke="var(--surface)" stroke-width="1.5" />`;
    } else if (hitA) {
      svg += `<circle cx="${cx}" cy="${SLOT_TOP + 17}" r="6" fill="var(--chart-1)" stroke="var(--surface)" stroke-width="1.5" />`;
    } else if (hitB) {
      svg += `<circle cx="${cx}" cy="${SLOT_TOP + 17}" r="6" fill="var(--chart-4)" stroke="var(--surface)" stroke-width="1.5" />`;
    }
    svg += `<text x="${cx}" y="${SLOT_TOP + (hit ? 36 : 29)}" text-anchor="middle" font-size="9.5" font-weight="${hit ? "700" : "600"}" fill="${hit ? "var(--fg)" : "var(--muted)"}">${esc(sl.label)}</text>`;
    svg += `<text x="${cx}" y="${SLOT_TOP + (hit ? 47 : 41)}" text-anchor="middle" font-size="8" fill="var(--muted)">${esc(sl.sub)}</text>`;
  }

  svg += `</svg>`;
  document.getElementById("boardWrap").innerHTML = svg;
  document.querySelectorAll('[data-action="cmp"]').forEach((el) => {
    el.addEventListener("click", () => {
      const tag = el.dataset.tag;
      const t = tag === "A" ? a : b;
      const rows = tag === "A" ? rowsA : rowsB;
      state.selected = {
        type: "compare_peg",
        tag,
        task: t,
        row: rows[Number(el.dataset.row)],
        lane: Number(el.dataset.lane),
      };
      renderInspector();
      syncMobileChrome();
      openMobileSheet();
    });
  });
  syncMobileChrome();
}
