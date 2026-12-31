import { clearSpaceScope, openCompare, openGalton } from "../runs/loading.js";
import { state } from "../state.js";
import { esc, fmtCost } from "../text/formatting.js";

export function updateSidebarNavUI() {
  document.querySelectorAll("#sidebarNav .nav-tab").forEach((b) => {
    b.classList.toggle("active", b.dataset.nav === state.sidebarNav);
  });
  document.getElementById("statusPills").style.display = state.sidebarNav === "runs" ? "flex" : "none";
}

export function renderSpaceBanner() {
  const el = document.getElementById("spaceBanner");
  const sp = state.activeSpace;
  if (!sp || state.sidebarNav !== "runs") {
    el.hidden = true;
    el.innerHTML = "";
    return;
  }
  el.hidden = false;
  const harnessTasks = state.tasks.filter((t) => t.hasHarness);
  el.innerHTML = `
    <div class="sb-head">
      <div>
        <div class="sb-title">${esc(sp.name)}</div>
        <div class="sb-id">${esc(sp.spaceId)} · ${esc(sp.kind)} · ep.${sp.epoch}${sp.createdBy ? ` · ${esc(sp.createdBy)}` : ""}</div>
      </div>
      <button class="mini-btn ghost" id="btnClearSpace" title="Show all spaces">← All</button>
    </div>
    <div class="sb-stats">${sp.rootTaskCount} run${sp.rootTaskCount === 1 ? "" : "s"}${sp.subagentCount ? ` + ${sp.subagentCount} sub` : ""} · ${sp.totalCalls} calls · ${sp.totalErrors} err · ${fmtCost(sp.totalCost)}</div>
    <div class="sb-actions">
      <button class="mini-btn primary" id="btnSpaceGalton" ${harnessTasks.length < 1 ? "disabled" : ""}>Galton Space (${harnessTasks.length})</button>
      <button class="mini-btn" id="btnSpaceCompare" ${harnessTasks.length < 2 ? "disabled" : ""}>Compare Latest 2</button>
    </div>
  `;
  document.getElementById("btnClearSpace").addEventListener("click", () => void clearSpaceScope());
  document
    .getElementById("btnSpaceGalton")
    .addEventListener("click", () => void openGalton(null, sp.spaceId));
  document.getElementById("btnSpaceCompare").addEventListener("click", () => {
    if (harnessTasks.length >= 2) void openCompare(harnessTasks[0].taskId, harnessTasks[1].taskId);
  });
}

export function renderSelectionBar() {
  const bar = document.getElementById("selectionBar");
  const n = state.checkedIds.size;
  if (n === 0 || state.sidebarNav !== "runs") {
    bar.hidden = true;
    return;
  }
  bar.hidden = false;
  document.getElementById("selCount").textContent = `${n} run${n === 1 ? "" : "s"} selected`;
  document.getElementById("btnSelCompare").disabled = n !== 2;
  document.getElementById("btnSelGalton").disabled = n < 2;
}
