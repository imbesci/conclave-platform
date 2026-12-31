import { state } from "../../state.js";
import { esc } from "../../text/formatting.js";
import { LEFT_M, laneX } from "../geometry.js";
import { LANE_ICON_PATHS } from "../icons.js";

export function drawLanes(board) {
  const { colW, laneCounts, HEADER_H, BOARD_TOP, BOARD_H, SLOT_TOP, task } = board;
  let svg = "";
  for (let c = 0; c < state.lanes.length; c++) {
    const lane = state.lanes[c];
    const x0 = LEFT_M + c * colW;
    const cx = laneX(c);
    const isLocked = Boolean((task.deniedLanes || {})[String(c)]);
    const hits = laneCounts[c];

    if (isLocked) {
      svg += `<rect x="${x0 + 3}" y="${BOARD_TOP}" width="${colW - 6}" height="${BOARD_H - 2}" rx="5" fill="url(#lockHatch)" stroke="var(--warning)" stroke-opacity="0.28" stroke-dasharray="3 3" />`;
    }
    if (c > 0) {
      svg += `<line x1="${x0}" y1="${BOARD_TOP + 2}" x2="${x0}" y2="${SLOT_TOP}" stroke="var(--border)" stroke-width="0.75" />`;
    }

    const headFill = isLocked ? "var(--warning)" : hits > 0 ? "var(--fg)" : "var(--muted)";
    const iconCol = isLocked ? "var(--warning)" : hits > 0 ? "var(--primary)" : "var(--muted)";
    const pillBg = isLocked
      ? "color-mix(in srgb, var(--warning) 11%, transparent)"
      : hits > 0
        ? "color-mix(in srgb, var(--primary) 8%, transparent)"
        : "transparent";
    const pillBorder = isLocked
      ? "color-mix(in srgb, var(--warning) 38%, transparent)"
      : hits > 0
        ? "color-mix(in srgb, var(--primary) 24%, transparent)"
        : "transparent";

    svg += `<g class="lane-header-click" data-action="lane" data-lane="${c}">`;
    svg += `<rect x="${x0 + 3}" y="4" width="${colW - 6}" height="${HEADER_H - 10}" rx="8" fill="${pillBg}" stroke="${pillBorder}" />`;
    svg += `<g transform="translate(${cx - 7}, 9) scale(0.875)" fill="none" stroke="${iconCol}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${LANE_ICON_PATHS[c] || ""}</g>`;
    svg += `<text x="${cx}" y="35" text-anchor="middle" font-size="9.2" font-weight="600" fill="${headFill}">${esc(lane.short[0])}</text>`;
    svg += `<text x="${cx}" y="46" text-anchor="middle" font-size="9.2" font-weight="600" fill="${headFill}">${esc(lane.short[1])}</text>`;
    if (isLocked) {
      svg += `<text x="${cx}" y="58" text-anchor="middle" font-family="var(--font-mono)" font-size="7.6" font-weight="700" fill="var(--warning)">LOCKED</text>`;
    } else if (hits > 0) {
      svg += `<text x="${cx}" y="58" text-anchor="middle" font-family="var(--font-mono)" font-size="8" font-weight="600" fill="var(--primary)">${hits} call${hits === 1 ? "" : "s"}</text>`;
    }
    svg += `</g>`;
  }
  return svg;
}
