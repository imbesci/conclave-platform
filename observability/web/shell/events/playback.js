import { renderBoard } from "../../board/board.js";
import { playDrop, stepTurn, stopAnim } from "../../board/playback.js";
import { renderInspector } from "../../inspector/inspector.js";
import { state } from "../../state.js";

export function bindPlayback() {
  document.getElementById("btnPlay").addEventListener("click", playDrop);
  document.getElementById("btnPrev").addEventListener("click", () => stepTurn(-1));
  document.getElementById("btnNext").addEventListener("click", () => stepTurn(1));
  document.getElementById("btnAll").addEventListener("click", () => {
    stopAnim();
    state.visibleStep = null;
    renderBoard();
    renderInspector();
  });
  document.getElementById("btnFold").addEventListener("click", () => {
    stopAnim();
    state.foldLoops = !state.foldLoops;
    state.visibleStep = null;
    state.selected = null;
    renderBoard();
    renderInspector();
  });
  document.getElementById("btnSpeed").addEventListener("click", () => {
    state.playSpeedMs = state.playSpeedMs === 480 ? 200 : 480;
    document.getElementById("btnSpeed").textContent = state.playSpeedMs === 200 ? "2×" : "1×";
  });
}
