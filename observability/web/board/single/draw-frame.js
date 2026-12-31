import { LEFT_M, PLAY_W } from "../geometry.js";

export function drawFrame(board) {
  const { BOARD_TOP, BOARD_H } = board;
  let svg = "";
  svg += `
    <defs>
      <pattern id="lockHatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <line x1="0" y1="0" x2="0" y2="8" stroke="var(--warning)" stroke-opacity="0.16" stroke-width="2" />
      </pattern>
      <linearGradient id="hopperGrad" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="var(--surface-2)" stop-opacity="0.95" />
        <stop offset="100%" stop-color="var(--board-bg)" stop-opacity="0.3" />
      </linearGradient>
      <filter id="puckGlow" x="-40%" y="-40%" width="180%" height="180%">
        <feGaussianBlur stdDeviation="2.6" result="blur" />
        <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
      </filter>
    </defs>
  `;

  svg += `<rect x="${LEFT_M}" y="${BOARD_TOP - 4}" width="${PLAY_W}" height="${BOARD_H + 4}" rx="10" fill="var(--board-bg)" stroke="var(--border-strong)" stroke-width="1" />`;
  return svg;
}

export function drawHopper(board) {
  const { HEADER_H, BOARD_TOP, rowY, midX, rows } = board;
  let svg = "";
  svg += `<path d="M ${midX - 54} ${HEADER_H - 1} L ${midX + 54} ${HEADER_H - 1} L ${midX + 19} ${BOARD_TOP - 4} L ${midX - 19} ${BOARD_TOP - 4} Z" fill="url(#hopperGrad)" stroke="var(--border-strong)" stroke-width="1" />`;

  for (let i = 0; i < rows.length; i++) {
    const y = rowY(i);
    if (i % 2 === 1) {
      svg += `<path d="M ${LEFT_M} ${y - 8} Q ${LEFT_M + 8} ${y} ${LEFT_M} ${y + 8}" fill="var(--border-strong)" fill-opacity="0.55" />`;
      svg += `<path d="M ${LEFT_M + PLAY_W} ${y - 8} Q ${LEFT_M + PLAY_W - 8} ${y} ${LEFT_M + PLAY_W} ${y + 8}" fill="var(--border-strong)" fill-opacity="0.55" />`;
    }
  }
  return svg;
}
