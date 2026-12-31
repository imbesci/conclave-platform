import { SVG_ICONS } from "./icons.js";
import { openSpace } from "../runs/loading.js";
import { isMobile, openMobileDrawer, syncMobileChrome } from "../shell/mobile.js";
import { state } from "../state.js";
import { esc, fmtCost, fmtTokens } from "../text/formatting.js";

export function updateModeButtons() {
  document.querySelectorAll("#modeSwitch .seg, #mobileModeSwitch .seg").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === state.view);
  });
}

export function renderSummary() {
  const el = document.getElementById("summaryCard");

  if (state.view === "compare" && state.comparePair) {
    const { a, b } = state.comparePair;
    el.innerHTML = `
      <div class="summary-header">
        <div class="title-cluster">
          <span class="task-id-btn" style="cursor:default">Compare Mode · 2 Overlaid Runs</span>
          <span class="badge" style="color:var(--chart-1);border-color:color-mix(in srgb,var(--chart-1) 42%,transparent)">Run A: ${esc(a.taskId.slice(0, 12))} (${a.turns.length}t)</span>
          <span class="badge" style="color:var(--chart-4);border-color:color-mix(in srgb,var(--chart-4) 42%,transparent)">Run B: ${esc(b.taskId.slice(0, 12))} (${b.turns.length}t)</span>
        </div>
      </div>
      <p class="prompt-line"><strong>A:</strong> "${esc(a.prompt || a.purpose)}"<br><strong>B:</strong> "${esc(b.prompt || b.purpose)}"</p>
      <div class="kpis">
        <div class="kpi"><span class="kpi-label">Run A Calls</span><span class="kpi-val">${a.totalCalls}${a.totalErrors ? ` (<span style="color:var(--destructive)">${a.totalErrors}e</span>)` : ""}</span></div>
        <div class="kpi"><span class="kpi-label">Run B Calls</span><span class="kpi-val">${b.totalCalls}${b.totalErrors ? ` (<span style="color:var(--destructive)">${b.totalErrors}e</span>)` : ""}</span></div>
        <div class="kpi"><span class="kpi-label">Run A Cost</span><span class="kpi-val">${fmtCost(a.totalCost)}</span></div>
        <div class="kpi"><span class="kpi-label">Run B Cost</span><span class="kpi-val">${fmtCost(b.totalCost)}</span></div>
        <div class="kpi"><span class="kpi-label">Run A Slot</span><span class="kpi-val">${esc(a.outcomeSlot)}</span></div>
        <div class="kpi"><span class="kpi-label">Run B Slot</span><span class="kpi-val">${esc(b.outcomeSlot)}</span></div>
      </div>
    `;
    return;
  }

  if (state.view === "galton" && state.galtonData) {
    const g = state.galtonData;
    const scope = state.activeSpace ? ` · ${esc(state.activeSpace.name)}` : "";
    el.innerHTML = `
      <div class="summary-header">
        <div class="title-cluster">
          <span class="task-id-btn" style="cursor:default">Galton Density Map${scope}</span>
          <span class="badge">${g.taskCount} runs</span>
          <span class="badge ok">${(g.slots.answer || []).length} Answer</span>
          <span class="badge" style="color:var(--chart-2)">${(g.slots.deliverable || []).length} Deliverable</span>
          <span class="badge" style="color:var(--chart-1)">${(g.slots.interactive || []).length} Interactive</span>
          ${(g.slots.cancelled || []).length ? `<span class="badge err">${g.slots.cancelled.length} Cancelled</span>` : ""}
        </div>
      </div>
      <p class="prompt-line">Peg size scales with call density across all <strong>${g.taskCount}</strong> runs; ribbons thicken with lane-to-lane transitions; bottom pockets stack terminal outcomes. Check any subset of runs in the sidebar to filter the cohort.</p>
      <div class="kpis">
        <div class="kpi"><span class="kpi-label">Runs</span><span class="kpi-val">${g.taskCount}</span></div>
        <div class="kpi"><span class="kpi-label">Turns</span><span class="kpi-val">${g.totalTurns}</span></div>
        <div class="kpi"><span class="kpi-label">Tool Calls</span><span class="kpi-val">${g.totalCalls}</span></div>
        <div class="kpi"><span class="kpi-label">Tool Errors</span><span class="kpi-val ${g.totalErrors ? "err" : ""}">${g.totalErrors}</span></div>
        <div class="kpi"><span class="kpi-label">Tokens</span><span class="kpi-val">${fmtTokens(g.totalTokens)}</span></div>
        <div class="kpi"><span class="kpi-label">Total Cost</span><span class="kpi-val">${fmtCost(g.totalCost)}</span></div>
      </div>
    `;
    return;
  }

  const task = state.activeTask;
  if (!task) return;
  const subCount = Math.max(0, Object.keys(task.convRoles || {}).length - 1);
  const lockCount = Object.keys(task.deniedLanes || {}).length;
  const statusCls = task.status === "done" ? "ok" : task.status === "running" ? "" : "err";
  const taintBadges = (task.taintNames || [])
    .filter((l) => l !== "unlabeled")
    .map((l) => `<span class="badge taint">${SVG_ICONS.shield}${esc(l)}</span>`)
    .join("");

  el.innerHTML = `
    <div class="summary-header">
      <div class="title-cluster">
        <button class="task-id-btn" id="copyTaskId" title="Click to copy task_id">
          <span>${esc(task.taskId)}</span>
          ${SVG_ICONS.copy}
        </button>
        <span class="badge ${statusCls}">${esc(task.status)}</span>
        <span class="badge ${task.spaceId ? "clickable" : ""}" id="openTaskSpace" title="${task.spaceId ? `Click to view all agent runs in ${esc(task.spaceId)}` : ""}">
          ${SVG_ICONS.space}
          <span>${esc(task.spaceName.slice(0, 32))}</span>
        </span>
        ${subCount > 0 ? `<span class="badge sub">${SVG_ICONS.branch}${subCount} subagent${subCount > 1 ? "s" : ""}</span>` : ""}
        ${lockCount > 0 ? `<span class="badge warn">${SVG_ICONS.lock}${lockCount} policy-locked</span>` : ""}
        ${taintBadges}
      </div>
    </div>
    <p class="prompt-line" id="promptLine" title="Tap to expand">${task.prompt ? `<strong>Instruction:</strong> "${esc(task.prompt)}"` : `<strong>Purpose:</strong> ${esc(task.purpose)} (${esc(task.agentRole)})`}</p>
    <div class="kpis">
      <div class="kpi"><span class="kpi-label">Turns</span><span class="kpi-val">${(task.turns || []).length}</span></div>
      <div class="kpi"><span class="kpi-label">Tool Calls</span><span class="kpi-val">${task.totalCalls}</span></div>
      <div class="kpi"><span class="kpi-label">Tool Errors</span><span class="kpi-val ${task.totalErrors ? "err" : ""}">${task.totalErrors}</span></div>
      <div class="kpi"><span class="kpi-label">Tokens</span><span class="kpi-val">${fmtTokens(task.totalTokens)}</span></div>
      <div class="kpi"><span class="kpi-label">Cost</span><span class="kpi-val">${fmtCost(task.totalCost)}</span></div>
      <div class="kpi"><span class="kpi-label">Duration</span><span class="kpi-val">${task.durationSec != null ? task.durationSec + "s" : "—"}</span></div>
    </div>
  `;

  const copyBtn = document.getElementById("copyTaskId");
  if (copyBtn) {
    copyBtn.addEventListener("click", () => {
      navigator.clipboard?.writeText(task.taskId);
      const span = copyBtn.querySelector("span");
      span.textContent = "Copied!";
      setTimeout(() => (span.textContent = task.taskId), 1000);
    });
  }
  const spaceBtn = document.getElementById("openTaskSpace");
  if (spaceBtn && task.spaceId) {
    spaceBtn.addEventListener("click", () => {
      void openSpace(task.spaceId, { keepActiveTask: true });
      if (isMobile()) openMobileDrawer();
    });
  }
  const promptEl = document.getElementById("promptLine");
  if (promptEl) {
    promptEl.addEventListener("click", () => promptEl.classList.toggle("expanded"));
  }
  syncMobileChrome();
}

export function renderLegend() {
  const el = document.getElementById("legend");
  if (state.view === "compare") {
    el.innerHTML = `
      <span class="leg-item"><span class="leg-dot" style="background:var(--chart-1)"></span>Run A</span>
      <span class="leg-item"><span class="leg-dot" style="background:var(--chart-4)"></span>Run B</span>
      <span class="leg-item"><span class="leg-ring"></span>Error</span>
      <span class="leg-item"><span class="leg-lock"></span>Locked</span>
    `;
    return;
  }
  if (state.view === "galton") {
    el.innerHTML = `
      <span class="leg-item"><span class="leg-dot" style="background:var(--chart-1)"></span>Call Density</span>
      <span class="leg-item"><span class="leg-ring"></span>Errors</span>
    `;
    return;
  }
  const roles = Object.values(state.activeTask?.convRoles || {});
  let html = `<span class="leg-item"><span class="leg-dot" style="background:var(--chart-1)"></span>Lead</span>`;
  if (roles.includes("subagent-1"))
    html += `<span class="leg-item"><span class="leg-dot" style="background:var(--chart-2)"></span>Sub 1</span>`;
  if (roles.includes("subagent-2"))
    html += `<span class="leg-item"><span class="leg-dot" style="background:var(--chart-3)"></span>Sub 2</span>`;
  html += `<span class="leg-item"><span class="leg-ring"></span>Error</span>`;
  html += `<span class="leg-item"><span class="leg-lock"></span>Locked</span>`;
  el.innerHTML = html;
}
