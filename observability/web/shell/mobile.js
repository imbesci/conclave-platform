import { SVG_ICONS } from "../board/icons.js";
import { buildRows, defaultSelection } from "../board/rows.js";
import { renderJumpDropdown } from "../sidebar/jump-dropdown.js";
import { state } from "../state.js";

export function isMobile() {
  return window.matchMedia("(max-width: 900px)").matches;
}

export function closeMobileOverlays() {
  document.getElementById("sidebarDrawer")?.classList.remove("mobile-open");
  document.getElementById("inspectorSheet")?.classList.remove("mobile-open");
  document.getElementById("jumpShell")?.classList.remove("mobile-open");
  const bd = document.getElementById("mobileBackdrop");
  if (bd) bd.hidden = true;
}

export function openMobileDrawer() {
  closeMobileOverlays();
  document.getElementById("sidebarDrawer")?.classList.add("mobile-open");
  const bd = document.getElementById("mobileBackdrop");
  if (bd) bd.hidden = false;
}

export function openMobileSheet() {
  if (!isMobile()) return;
  closeMobileOverlays();
  document.getElementById("inspectorSheet")?.classList.add("mobile-open");
  const bd = document.getElementById("mobileBackdrop");
  if (bd) bd.hidden = false;
}

export function openMobileSearch() {
  const shell = document.getElementById("jumpShell");
  const isOpen = shell?.classList.contains("mobile-open");
  closeMobileOverlays();
  if (!isOpen && shell) {
    shell.classList.add("mobile-open");
    const bd = document.getElementById("mobileBackdrop");
    if (bd) bd.hidden = false;
    const inp = document.getElementById("jumpInput");
    inp?.focus();
    renderJumpDropdown(inp?.value || "");
  }
}

export function syncMobileChrome() {
  const ctx = document.getElementById("mobileContextLabel");
  if (ctx) {
    if (state.activeSpace) {
      ctx.textContent = `${state.activeSpace.name} (${state.activeSpace.rootTaskCount})`;
    } else if (state.activeTask) {
      ctx.textContent = `${state.activeTask.spaceName} · ${state.tasks.length} runs`;
    } else {
      ctx.textContent = `Runs (${state.tasks.length})`;
    }
  }

  const dockPlay = document.getElementById("dockPlay");
  const dockPlayIcon = document.getElementById("dockPlayIcon");
  const dockPlayText = document.getElementById("dockPlayText");
  const dockPrev = document.getElementById("dockPrev");
  const dockNext = document.getElementById("dockNext");
  const dockStep = document.getElementById("dockStepLabel");
  const dockInsp = document.getElementById("dockInspect");
  const dockInspLbl = document.getElementById("dockInspectLabel");
  if (!dockPlay) return;

  if (state.view !== "single" || !state.activeTask) {
    dockPlay.disabled = true;
    dockPrev.disabled = true;
    dockNext.disabled = true;
    dockPlayIcon.innerHTML = SVG_ICONS.play;
    dockPlayText.textContent = "Drop";
    dockStep.textContent = state.view === "compare" ? "A/B" : "Map";
    dockInsp.classList.remove("has-err");
    dockInspLbl.textContent = state.view === "compare" ? "Compare details" : "Density details";
    return;
  }

  const rows = buildRows(state.activeTask, state.foldLoops);
  const maxStep = rows.length;
  const curStep = state.visibleStep === null ? maxStep : Math.min(state.visibleStep, maxStep);
  dockPlay.disabled = maxStep === 0;
  dockPrev.disabled = curStep <= 1;
  dockNext.disabled = curStep >= maxStep;
  dockPlayIcon.innerHTML = state.playing ? SVG_ICONS.pause : SVG_ICONS.play;
  dockPlayText.textContent = state.playing ? "Pause" : "Drop";
  dockStep.textContent = state.visibleStep === null ? "All" : `${curStep}/${maxStep}`;

  const sel = state.selected || defaultSelection(rows);
  if (sel?.type === "locked" && state.lanes[sel.lane]) {
    dockInsp.classList.remove("has-err");
    dockInspLbl.textContent = `Locked · ${state.lanes[sel.lane].name}`;
  } else if (sel?.type === "unhit" && state.lanes[sel.lane]) {
    dockInsp.classList.remove("has-err");
    dockInspLbl.textContent = `Not taken · ${state.lanes[sel.lane].name}`;
  } else if (rows[sel?.rowIdx]) {
    const r = rows[sel.rowIdx];
    const calls =
      sel.lane >= 0 && r.byLane.has(sel.lane) ? r.byLane.get(sel.lane) : r.turns.flatMap((t) => t.calls);
    const errs = calls.filter((c) => c.isError).length;
    const laneName = sel.lane >= 0 && state.lanes[sel.lane] ? state.lanes[sel.lane].name : "Reply";
    dockInsp.classList.toggle("has-err", errs > 0);
    dockInspLbl.textContent = `T${r.seqStart} · ${laneName}${errs ? ` (${errs} err)` : ""}`;
  } else {
    dockInsp.classList.remove("has-err");
    dockInspLbl.textContent = "Inspect run";
  }
}
