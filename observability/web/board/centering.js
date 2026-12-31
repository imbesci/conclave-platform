import { isMobile } from "../shell/mobile.js";
import { state } from "../state.js";

export function centerBoardOnLane(laneIdx) {
  if (!isMobile() || state.mobileFitMode || laneIdx < 0) return;
  const wrap = document.getElementById("boardWrap");
  if (!wrap || wrap.scrollWidth <= wrap.clientWidth) return;
  const ratio = (laneIdx + 0.5) / Math.max(1, state.lanes.length);
  const target = ratio * wrap.scrollWidth - wrap.clientWidth / 2;
  wrap.scrollTo({ left: Math.max(0, target), behavior: "smooth" });
}
