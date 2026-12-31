import { syncMobileChrome } from "../../shell/mobile.js";
import { state } from "../../state.js";
import { esc } from "../../text/formatting.js";
import { W } from "../geometry.js";
import { buildRows } from "../rows.js";
import { hideTooltip } from "../tooltip.js";
import { bindBoardEvents } from "./board-events.js";
import { drawFrame, drawHopper } from "./draw-frame.js";
import { drawLanes } from "./draw-lanes.js";
import { drawPegs } from "./draw-pegs.js";
import { drawPuckPath } from "./draw-puck-path.js";
import { drawRowBands } from "./draw-rows.js";
import { drawSlots } from "./draw-slots.js";
import { layOutBoard } from "./layout.js";
import { updatePlaybackButtons } from "./playback-buttons.js";
import { tracePuckPath } from "./puck-path.js";

export function renderSingleBoard(task) {
  hideTooltip();
  const rows = buildRows(task, state.foldLoops);
  if (!rows.length) {
    renderMissingTranscript(task);
    return;
  }

  const board = layOutBoard(task, rows);
  updatePlaybackButtons(board);
  document.getElementById("boardWrap").innerHTML = drawBoard(board);
  bindBoardEvents(task, rows);
  syncMobileChrome();
}

function renderMissingTranscript(task) {
  document.getElementById("boardWrap").innerHTML = `
    <div class="empty-state">
      <strong>No harness transcript on disk for <code>${esc(task.taskId)}</code></strong><br>
      Status: <code>${esc(task.status)}</code> · Purpose: <code>${esc(task.purpose)}</code>${task.durationSec != null ? ` · Duration: ${task.durationSec}s` : ""}<br>
      <span style="font-size:11px">This task either ran without a Pi Durable harness file or was pruned from <code>.conclave/harness/</code>.</span>
    </div>`;
}

function drawBoard(board) {
  const { edges, rowSpecialNode } = tracePuckPath(board);
  return [
    `<svg class="plinko" viewBox="0 0 ${W} ${board.TOTAL_H}" xmlns="http://www.w3.org/2000/svg">`,
    drawFrame(board),
    drawLanes(board),
    drawHopper(board),
    drawRowBands(board),
    drawPuckPath(board, edges),
    drawPegs(board, rowSpecialNode),
    drawSlots(board),
    `</svg>`,
  ].join("");
}
