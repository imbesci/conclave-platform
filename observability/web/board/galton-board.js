import { LEFT_M, PLAY_W, W, bezierArc, laneX } from "./geometry.js";
import { LANE_ICON_PATHS, SLOT_COLORS } from "./icons.js";
import { hideTooltip } from "./tooltip.js";
import { renderInspector } from "../inspector/inspector.js";
import { openMobileSheet, syncMobileChrome } from "../shell/mobile.js";
import { state } from "../state.js";
import { esc } from "../text/formatting.js";

export function renderGaltonBoard() {
  hideTooltip();
  const g = state.galtonData;
  if (!g) return;
  const colW = PLAY_W / state.lanes.length;

  document.getElementById("btnPlay").disabled = true;
  document.getElementById("btnPrev").disabled = true;
  document.getElementById("btnNext").disabled = true;
  document.getElementById("btnAll").disabled = true;
  document.getElementById("btnFold").disabled = true;
  document.getElementById("stepLabel").textContent = `${g.taskCount} Runs`;

  const HEADER_H = 72;
  const HOPPER_H = 30;
  const ROW_H = 58;
  const BOARD_TOP = HEADER_H + HOPPER_H;
  const BOARD_H = g.bands.length * ROW_H + 22;
  const SLOT_TOP = BOARD_TOP + BOARD_H;
  const SLOT_H = 60;
  const TOTAL_H = SLOT_TOP + SLOT_H + 10;
  const bandY = (b) => BOARD_TOP + 26 + b * ROW_H;
  const maxCalls = Math.max(1, ...g.cells.flat().map((c) => c.calls));
  const midX = LEFT_M + PLAY_W / 2;

  let svg = `<svg class="plinko" viewBox="0 0 ${W} ${TOTAL_H}" xmlns="http://www.w3.org/2000/svg">`;
  svg += `<rect x="${LEFT_M}" y="${BOARD_TOP - 4}" width="${PLAY_W}" height="${BOARD_H + 4}" rx="10" fill="var(--board-bg)" stroke="var(--border-strong)" stroke-width="1" />`;

  for (let c = 0; c < state.lanes.length; c++) {
    const x0 = LEFT_M + c * colW;
    const cx = laneX(c);
    const laneTotal = g.cells.reduce((s, row) => s + row[c].calls, 0);
    if (c > 0)
      svg += `<line x1="${x0}" y1="${BOARD_TOP + 2}" x2="${x0}" y2="${SLOT_TOP}" stroke="var(--border)" stroke-width="0.75" />`;
    const col = laneTotal > 0 ? "var(--fg)" : "var(--muted)";
    svg += `<g transform="translate(${cx - 7}, 9) scale(0.875)" fill="none" stroke="${laneTotal > 0 ? "var(--primary)" : "var(--muted)"}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${LANE_ICON_PATHS[c] || ""}</g>`;
    svg += `<text x="${cx}" y="35" text-anchor="middle" font-size="9.2" font-weight="600" fill="${col}">${esc(state.lanes[c].short[0])}</text>`;
    svg += `<text x="${cx}" y="46" text-anchor="middle" font-size="9.2" font-weight="600" fill="${col}">${esc(state.lanes[c].short[1])}</text>`;
    svg += `<text x="${cx}" y="58" text-anchor="middle" font-family="var(--font-mono)" font-size="8" font-weight="600" fill="${laneTotal ? "var(--primary)" : "var(--muted)"}">${laneTotal} hits</text>`;
  }

  svg += `<text x="${midX}" y="${HEADER_H + 16}" text-anchor="middle" font-size="10" font-weight="600" fill="var(--muted)">${g.taskCount} Runs Dropped · Normalized Depth Phases</text>`;

  for (let b = 0; b < g.bands.length; b++) {
    const y = bandY(b);
    svg += `<text x="${LEFT_M - 9}" y="${y + 3}" text-anchor="end" font-family="var(--font-mono)" font-size="9.5" fill="var(--muted)">P${b + 1}</text>`;
    const rowSum = g.cells[b].reduce((s, c) => s + c.calls, 0);
    svg += `<text x="${LEFT_M + PLAY_W + 9}" y="${y + 3}" font-family="var(--font-mono)" font-size="8.5" fill="var(--muted)">${rowSum} calls</text>`;
  }

  for (const [k, cnt] of Object.entries(g.transitions || {})) {
    const [p1, p2] = k.split("->");
    const [b1, l1] = p1.split(",").map(Number);
    const [b2, l2] = p2.split(",").map(Number);
    const sw = Math.min(11, 1.3 + cnt * 1.1);
    svg += `<path d="${bezierArc(laneX(l1), bandY(b1), laneX(l2), bandY(b2))}" fill="none" stroke="var(--chart-1)" stroke-width="${sw}" stroke-opacity="${Math.min(0.45, 0.1 + cnt * 0.06)}" stroke-linecap="round" />`;
  }

  for (let b = 0; b < g.bands.length; b++) {
    const y = bandY(b);
    for (let c = 0; c < state.lanes.length; c++) {
      const cell = g.cells[b][c];
      const cx = laneX(c);
      if (cell.calls === 0) {
        svg += `<circle cx="${cx}" cy="${y}" r="2.6" fill="var(--muted)" fill-opacity="0.25" />`;
      } else {
        const r = 7.5 + (cell.calls / maxCalls) * 11.5;
        svg += `<g class="peg-hit" data-action="galton" data-band="${b}" data-lane="${c}">`;
        if (cell.errors > 0)
          svg += `<circle cx="${cx}" cy="${y}" r="${r + 2.8}" fill="none" stroke="var(--destructive)" stroke-width="2" />`;
        svg += `<circle class="peg-core" cx="${cx}" cy="${y}" r="${r.toFixed(1)}" fill="var(--chart-1)" fill-opacity="${(0.5 + 0.46 * (cell.calls / maxCalls)).toFixed(2)}" stroke="var(--board-bg)" stroke-width="1.8" />`;
        svg += `<text x="${cx}" y="${y + 3.2}" text-anchor="middle" font-family="var(--font-mono)" font-size="9" font-weight="700" fill="#ffffff">${cell.calls}</text>`;
        svg += `</g>`;
      }
    }
  }

  const sw = PLAY_W / state.slots.length;
  for (let s = 0; s < state.slots.length; s++) {
    const sl = state.slots[s];
    const sc = SLOT_COLORS[sl.id] || "var(--primary)";
    const x0 = LEFT_M + s * sw;
    const cx = x0 + sw / 2;
    const pucks = (g.slots || {})[sl.id] || [];
    const hit = pucks.length > 0;
    svg += `<line x1="${x0}" y1="${SLOT_TOP - 3}" x2="${x0}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" />`;
    if (s === state.slots.length - 1)
      svg += `<line x1="${x0 + sw}" y1="${SLOT_TOP - 3}" x2="${x0 + sw}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" />`;
    svg += `<rect x="${x0 + 4}" y="${SLOT_TOP + 3}" width="${sw - 8}" height="${SLOT_H - 6}" rx="8" fill="${hit ? `color-mix(in srgb, ${sc} 15%, var(--board-bg))` : "var(--bg-subtle)"}" stroke="${hit ? sc : "var(--border)"}" stroke-width="${hit ? 1.6 : 0.9}" />`;
    const showPucks = pucks.slice(0, 6);
    showPucks.forEach((_, idx) => {
      const px = cx + (idx - (showPucks.length - 1) / 2) * 11;
      svg += `<circle cx="${px}" cy="${SLOT_TOP + 18}" r="4.8" fill="${sc}" stroke="var(--surface)" stroke-width="1.3" />`;
    });
    svg += `<text x="${cx}" y="${SLOT_TOP + 38}" text-anchor="middle" font-size="9.5" font-weight="${hit ? "700" : "600"}" fill="${hit ? "var(--fg)" : "var(--muted)"}">${esc(sl.label)}</text>`;
    svg += `<text x="${cx}" y="${SLOT_TOP + 50}" text-anchor="middle" font-family="var(--font-mono)" font-size="8.5" fill="var(--muted)">${pucks.length}/${g.taskCount} runs</text>`;
  }
  svg += `</svg>`;
  document.getElementById("boardWrap").innerHTML = svg;

  document.querySelectorAll('[data-action="galton"]').forEach((el) => {
    el.addEventListener("click", () => {
      const band = Number(el.dataset.band);
      const lane = Number(el.dataset.lane);
      state.selected = {
        type: "galton_cell",
        band,
        bandName: g.bands[band],
        lane,
        cell: g.cells[band][lane],
      };
      renderInspector();
      syncMobileChrome();
      openMobileSheet();
    });
  });
  syncMobileChrome();
}
