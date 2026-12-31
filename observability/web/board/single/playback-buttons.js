import { state } from "../../state.js";
import { SVG_ICONS } from "../icons.js";

export function updatePlaybackButtons({ curStep, maxStep }) {
  document.getElementById("btnPlay").disabled = false;
  document.getElementById("btnPrev").disabled = curStep <= 1;
  document.getElementById("btnNext").disabled = curStep >= maxStep;
  document.getElementById("btnAll").disabled = false;
  document.getElementById("btnFold").disabled = false;
  document.getElementById("btnFold").classList.toggle("toggled", state.foldLoops);
  document.getElementById("playIcon").innerHTML = state.playing ? SVG_ICONS.pause : SVG_ICONS.play;
  document.getElementById("playText").textContent = state.playing ? "Pause" : "Drop Puck";
  document.getElementById("stepLabel").textContent =
    state.visibleStep === null ? `All (${maxStep})` : `Step ${curStep}/${maxStep}`;
}
