import { state } from "../../state.js";
import { bezierArc, laneX } from "../geometry.js";
import { ROLE_COLORS } from "../icons.js";

export function drawPuckPath(board, edges) {
  const { curStep, HEADER_H, rowY, midX, rows } = board;
  let svg = "";
  for (const e of edges) {
    if (e.step > curStep) continue;
    const isLatest = state.visibleStep !== null && e.step === curStep;
    const strokeW = isLatest ? 3.2 : e.dashed ? 1.8 : 2.4;
    const op = isLatest ? 0.96 : e.dashed ? 0.75 : 0.8;
    const d = bezierArc(e.x1, e.y1, e.x2, e.y2);
    svg += `<path d="${d}" fill="none" stroke="${e.color}" stroke-width="${strokeW + 4.5}" stroke-opacity="0.11" stroke-linecap="round" />`;
    svg += `<path d="${d}" fill="none" stroke="${e.color}" stroke-width="${strokeW}" stroke-opacity="${op}" stroke-linecap="round" ${e.dashed ? 'stroke-dasharray="4 3"' : ""} />`;
  }

  svg += `<circle cx="${midX}" cy="${HEADER_H + 17}" r="9.5" fill="var(--chart-1)" stroke="var(--surface)" stroke-width="2" filter="url(#puckGlow)" />`;
  svg += `<text x="${midX}" y="${HEADER_H + 20}" text-anchor="middle" font-family="var(--font-mono)" font-size="7.5" font-weight="800" fill="#ffffff">IN</text>`;

  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    if (i + 1 > curStep || r.lanesHit.length < 2) continue;
    const y = rowY(i);
    const col = ROLE_COLORS[r.role] || "var(--chart-1)";
    svg += `<line x1="${laneX(r.lanesHit[0])}" y1="${y}" x2="${laneX(r.lanesHit[r.lanesHit.length - 1])}" y2="${y}" stroke="${col}" stroke-opacity="0.28" stroke-width="2" stroke-dasharray="2 3" />`;
  }
  return svg;
}
