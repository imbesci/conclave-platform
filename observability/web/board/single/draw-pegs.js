import { state } from "../../state.js";
import { esc } from "../../text/formatting.js";
import { laneX } from "../geometry.js";
import { ROLE_COLORS } from "../icons.js";

export function drawPegs(board, rowSpecialNode) {
  const { task, rows, curStep, effectiveSel, rowY } = board;
  let svg = "";
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    const y = rowY(i);
    const active = i + 1 <= curStep;
    const roleColor = ROLE_COLORS[r.role] || "var(--chart-1)";

    for (let c = 0; c < state.lanes.length; c++) {
      const cx = laneX(c);
      const isLocked = Boolean((task.deniedLanes || {})[String(c)]);
      const calls = r.byLane.get(c);
      const isHit = active && calls && calls.length > 0;
      const isSelected = effectiveSel && effectiveSel.rowIdx === i && effectiveSel.lane === c;
      const peg = { i, c, cx, y, r, active, isSelected };

      if (isHit) svg += drawHitPeg(peg, calls, roleColor);
      else if (isLocked) svg += drawLockedPeg(peg);
      else svg += drawUntakenPeg(peg);
    }

    const spec = rowSpecialNode.get(i);
    if (spec && active) svg += drawEndingPeg(spec, i, effectiveSel);
  }
  return svg;
}

function drawHitPeg({ i, c, cx, y, r, isSelected }, calls, roleColor) {
  const callCount = calls.length;
  const errCount = calls.filter((x) => x.isError).length;
  const hasGate = calls.some((x) => x.name === "conclave__start_session" || x.name.startsWith("actions__"));
  const rad = Math.min(13.5, 8.5 + Math.log2(callCount + 1) * 2.0);

  let svg = "";
  svg += `<g class="peg-hit" data-action="peg" data-row="${i}" data-lane="${c}">`;
  svg += `<circle cx="${cx}" cy="${y}" r="16" fill="transparent" />`;
  if (isSelected)
    svg += `<circle cx="${cx}" cy="${y}" r="${rad + 5.5}" fill="none" stroke="var(--ring)" stroke-width="2" />`;
  if (state.rippleTarget && state.rippleTarget.rowIdx === i && state.rippleTarget.lane === c) {
    svg += `<circle class="puck-ripple" cx="${cx}" cy="${y}" r="9" fill="none" stroke="${roleColor}" />`;
  }
  if (r.foldCount > 1) {
    svg += `<circle cx="${cx}" cy="${y}" r="${rad + 3.6}" fill="none" stroke="${roleColor}" stroke-width="1.5" stroke-dasharray="3 2" />`;
  }
  if (errCount > 0) {
    svg += `<circle cx="${cx}" cy="${y}" r="${rad + 2.8}" fill="none" stroke="var(--destructive)" stroke-width="2.2" />`;
  }
  if (hasGate) {
    const s = rad + 1;
    svg += `<polygon class="peg-core" points="${cx},${y - s} ${cx + s},${y} ${cx},${y + s} ${cx - s},${y}" fill="var(--chart-5)" stroke="var(--board-bg)" stroke-width="2" />`;
  } else {
    svg += `<circle class="peg-core" cx="${cx}" cy="${y}" r="${rad}" fill="${roleColor}" stroke="var(--board-bg)" stroke-width="2" />`;
  }
  const innerTxt = r.foldCount > 1 ? `×${callCount}` : callCount > 1 ? String(callCount) : "";
  if (innerTxt) {
    svg += `<text x="${cx}" y="${y + 3.2}" text-anchor="middle" font-family="var(--font-mono)" font-size="8.5" font-weight="700" fill="#ffffff">${innerTxt}</text>`;
  }
  if (errCount > 0) {
    svg += `<circle cx="${cx + rad - 1}" cy="${y - rad + 1}" r="4.8" fill="var(--destructive)" stroke="var(--board-bg)" stroke-width="1.4" />`;
    svg += `<text x="${cx + rad - 1}" y="${y - rad + 3.7}" text-anchor="middle" font-size="7.5" font-weight="800" fill="#ffffff">!</text>`;
  }
  svg += `</g>`;
  return svg;
}

function drawLockedPeg({ i, c, cx, y, active }) {
  let svg = "";
  svg += `<g class="peg-locked" data-action="locked" data-row="${i}" data-lane="${c}" opacity="${active ? 0.78 : 0.28}">`;
  svg += `<circle cx="${cx}" cy="${y}" r="13" fill="transparent" />`;
  svg += `<line x1="${cx - 2.6}" y1="${y - 2.6}" x2="${cx + 2.6}" y2="${y + 2.6}" stroke="var(--warning)" stroke-width="1.4" stroke-linecap="round" />`;
  svg += `<line x1="${cx + 2.6}" y1="${y - 2.6}" x2="${cx - 2.6}" y2="${y + 2.6}" stroke="var(--warning)" stroke-width="1.4" stroke-linecap="round" />`;
  svg += `</g>`;
  return svg;
}

function drawUntakenPeg({ i, c, cx, y, active, isSelected }) {
  let svg = "";
  svg += `<g class="peg-unhit" data-action="unhit" data-row="${i}" data-lane="${c}" opacity="${active ? 1 : 0.32}">`;
  svg += `<circle cx="${cx}" cy="${y}" r="12" fill="transparent" />`;
  svg += `<circle class="dot-core" cx="${cx}" cy="${y}" r="${isSelected ? 4.8 : 2.7}" fill="${isSelected ? "var(--ring)" : "var(--muted)"}" fill-opacity="${isSelected ? 0.92 : 0.32}" />`;
  svg += `</g>`;
  return svg;
}

function drawEndingPeg(spec, i, effectiveSel) {
  const pw = 56,
    ph = 19;
  const isSelSpec = effectiveSel && effectiveSel.rowIdx === i && effectiveSel.lane < 0;
  let svg = "";
  svg += `<g class="peg-hit" data-action="row" data-row="${i}">`;
  svg += `<rect class="peg-core" x="${spec.x - pw / 2}" y="${spec.y - ph / 2}" width="${pw}" height="${ph}" rx="9.5" fill="${spec.color}" stroke="${isSelSpec ? "var(--ring)" : "var(--board-bg)"}" stroke-width="${isSelSpec ? 2.2 : 1.8}" />`;
  svg += `<text x="${spec.x}" y="${spec.y + 3.2}" text-anchor="middle" font-size="8.5" font-weight="700" fill="#ffffff">${esc(spec.label)}</text>`;
  svg += `</g>`;
  return svg;
}
