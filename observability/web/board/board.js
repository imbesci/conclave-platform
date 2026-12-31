import { renderCompareBoard } from "./compare-board.js";
import { renderGaltonBoard } from "./galton-board.js";
import { renderSingleBoard } from "./single/single-board.js";
import { state } from "../state.js";

export function renderBoard() {
  if (state.view === "compare") renderCompareBoard();
  else if (state.view === "galton") renderGaltonBoard();
  else if (state.activeTask) renderSingleBoard(state.activeTask);
}
