import { state } from "../../state.js";
import { fmtTokens } from "../../text/formatting.js";
import { LEFT_M, PLAY_W } from "../geometry.js";
import { ROLE_COLORS } from "../icons.js";

export function drawRowBands(board) {
  const { colW, curStep, effectiveSel, ROW_H, rowY, maxRowTokens, rows } = board;
  let svg = "";
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    const y = rowY(i);
    const active = i + 1 <= curStep;
    const isSelRow = effectiveSel && effectiveSel.rowIdx === i;
    const roleColor = ROLE_COLORS[r.role] || "var(--muted)";

    svg += `<g opacity="${active ? 1 : 0.22}">`;
    svg += `<rect class="row-band" data-action="row" data-row="${i}" x="${LEFT_M + 2}" y="${y - ROW_H / 2 + 2}" width="${PLAY_W - 4}" height="${ROW_H - 4}" rx="6" fill="${isSelRow ? "color-mix(in srgb, var(--primary) 8%, transparent)" : "transparent"}" />`;
    const lbl = r.foldCount > 1 ? `T${r.seqStart}–${r.seqEnd}` : `T${r.seqStart}`;
    svg += `<text x="${LEFT_M - 9}" y="${y + 3.2}" text-anchor="end" font-family="var(--font-mono)" font-size="9.5" font-weight="${isSelRow ? "700" : "500"}" fill="${r.role === "lead" ? "var(--muted)" : roleColor}">${lbl}</text>`;

    const barW = Math.max(4, Math.round((r.tokens / maxRowTokens) * 44));
    const barX = LEFT_M + PLAY_W + 9;
    svg += `<rect x="${barX}" y="${y - 5}" width="${barW}" height="5.5" rx="2.75" fill="${roleColor}" fill-opacity="0.72" />`;
    svg += `<text x="${barX}" y="${y + 9.5}" font-family="var(--font-mono)" font-size="8.5" fill="var(--muted)">${fmtTokens(r.tokens)}</text>`;

    if (i < rows.length - 1) {
      const dy = y + ROW_H / 2;
      for (let c = 0; c < state.lanes.length - 1; c++) {
        const px = LEFT_M + (c + 1) * colW;
        svg += `<polygon points="${px},${dy - 2.4} ${px + 2.6},${dy + 2} ${px - 2.6},${dy + 2}" fill="var(--border-strong)" fill-opacity="0.65" />`;
      }
    }
    svg += `</g>`;
  }
  return svg;
}
