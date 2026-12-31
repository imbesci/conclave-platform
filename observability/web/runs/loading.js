import { apiGet } from "../api.js";
import { renderBoard } from "../board/board.js";
import { stopAnim } from "../board/playback.js";
import { renderLegend, renderSummary, updateModeButtons } from "../board/summary.js";
import { renderInspector } from "../inspector/inspector.js";
import { parseJumpInput, updateUrl } from "../shell/address.js";
import { closeMobileOverlays, isMobile, syncMobileChrome } from "../shell/mobile.js";
import { hideJumpDropdown } from "../sidebar/jump-dropdown.js";
import { renderSidebarList } from "../sidebar/run-list.js";
import { renderSpaceBanner, updateSidebarNavUI } from "../sidebar/space-banner.js";
import { state } from "../state.js";
import { esc } from "../text/formatting.js";

export async function loadSpaces() {
  const qs = new URLSearchParams({ limit: "80" });
  if (state.searchQuery && state.sidebarNav === "spaces") qs.set("q", state.searchQuery);
  try {
    const data = await apiGet(`/api/spaces?${qs.toString()}`);
    state.spaces = data.spaces || [];
    document.getElementById("spacesCount").textContent = String(state.spaces.length);
    if (state.sidebarNav === "spaces") renderSidebarList();
  } catch {
    state.spaces = [];
  }
}

export async function loadTasks(selectFirstIfNone = false) {
  if (state.activeSpaceId) {
    await openSpace(state.activeSpaceId, { keepActiveTask: !selectFirstIfNone, silentUrl: true });
    return;
  }
  const qs = new URLSearchParams({ limit: "80" });
  if (state.statusFilter !== "all") qs.set("status", state.statusFilter);
  if (state.searchQuery) qs.set("q", state.searchQuery);
  try {
    const data = await apiGet(`/api/tasks?${qs.toString()}`);
    state.tasks = data.tasks || [];
    if (data.lanes) state.lanes = data.lanes;
    if (data.slots) state.slots = data.slots;
    document.getElementById("runsCount").textContent = String(state.tasks.length);
    renderSpaceBanner();
    renderSidebarList();
    if (selectFirstIfNone && !state.activeTaskId && state.tasks.length > 0 && state.view === "single") {
      await openTask(state.tasks[0].taskId);
    }
  } catch (err) {
    document.getElementById("sidebarList").innerHTML = `<div class="error-banner">${esc(err.message)}</div>`;
  }
}

export async function openSpace(spaceId, opts = {}) {
  const { keepActiveTask = false, silentUrl = false, openView = null, keepDrawerOpen = false } = opts;
  state.activeSpaceId = spaceId;
  state.sidebarNav = "runs";
  updateSidebarNavUI();
  if (!keepActiveTask) state.checkedIds.clear();

  const qs = new URLSearchParams({ limit: "200" });
  if (state.statusFilter !== "all") qs.set("status", state.statusFilter);
  if (state.searchQuery) qs.set("q", state.searchQuery);

  try {
    const data = await apiGet(`/api/spaces/${encodeURIComponent(spaceId)}?${qs.toString()}`);
    state.activeSpace = data.space;
    state.tasks = data.tasks || [];
    if (data.lanes) state.lanes = data.lanes;
    if (data.slots) state.slots = data.slots;
    document.getElementById("runsCount").textContent = String(state.tasks.length);
    renderSpaceBanner();
    renderSidebarList();

    if (openView === "galton") {
      await openGalton(null, spaceId);
      return;
    }

    if (!keepActiveTask) {
      const firstWithHarness = state.tasks.find((t) => t.hasHarness) || state.tasks[0];
      if (firstWithHarness) {
        await openTask(firstWithHarness.taskId, { keepDrawerOpen });
      } else {
        state.activeTaskId = null;
        state.activeTask = null;
        if (!silentUrl) updateUrl({ space: spaceId });
        document.getElementById("summaryCard").innerHTML =
          `<div class="empty-state">No matching agent runs in <code>${esc(spaceId)}</code>.</div>`;
        document.getElementById("boardWrap").innerHTML =
          `<div class="empty-state">Try clearing the status filter above.</div>`;
        renderInspector();
      }
    } else if (!silentUrl) {
      updateUrl({ space: spaceId, task: state.activeTaskId });
    }
  } catch (err) {
    state.activeSpace = null;
    state.activeSpaceId = null;
    renderSpaceBanner();
    document.getElementById("summaryCard").innerHTML = `<div class="error-banner">${esc(err.message)}</div>`;
  }
}

export async function clearSpaceScope() {
  state.activeSpaceId = null;
  state.activeSpace = null;
  state.checkedIds.clear();
  renderSpaceBanner();
  updateUrl({ task: state.activeTaskId });
  await loadTasks(false);
}

export async function openTask(taskId, opts = {}) {
  const { keepDrawerOpen = false } = opts;
  stopAnim();
  state.view = "single";
  state.activeTaskId = taskId;
  state.visibleStep = null;
  state.selected = null;
  state.logs = null;
  state.logsTaskId = null;
  document.getElementById("logCountBadge").textContent = "";
  updateModeButtons();
  updateUrl({ task: taskId });
  renderSidebarList();

  try {
    const data = await apiGet(`/api/tasks/${encodeURIComponent(taskId)}/plinko`);
    state.activeTask = data.task;
    if (data.lanes) state.lanes = data.lanes;
    if (data.slots) state.slots = data.slots;
    renderSummary();
    renderLegend();
    renderBoard();
    renderInspector();
    syncMobileChrome();
    if (isMobile() && !keepDrawerOpen) closeMobileOverlays();
    if (state.inspectorTab === "logs") void loadLogsForActive();
  } catch (err) {
    document.getElementById("summaryCard").innerHTML = `<div class="error-banner">${esc(err.message)}</div>`;
    document.getElementById("boardWrap").innerHTML =
      `<div class="empty-state">Could not load task <code>${esc(taskId)}</code>.</div>`;
  }
}

export async function openCompare(aId, bId) {
  stopAnim();
  state.view = "compare";
  state.selected = null;
  updateModeButtons();
  updateUrl({ view: "compare", a: aId, b: bId });

  try {
    const data = await apiGet(`/api/compare?a=${encodeURIComponent(aId)}&b=${encodeURIComponent(bId)}`);
    state.comparePair = { a: data.a, b: data.b };
    if (data.lanes) state.lanes = data.lanes;
    if (data.slots) state.slots = data.slots;
    renderSummary();
    renderLegend();
    renderBoard();
    renderInspector();
    syncMobileChrome();
    if (isMobile()) closeMobileOverlays();
  } catch (err) {
    document.getElementById("summaryCard").innerHTML = `<div class="error-banner">${esc(err.message)}</div>`;
  }
}

export async function openGalton(ids, spaceIdOverride = null) {
  stopAnim();
  state.view = "galton";
  state.selected = null;
  updateModeButtons();
  const qs = new URLSearchParams();
  const sid = spaceIdOverride ?? state.activeSpaceId;
  if (ids && ids.length) {
    qs.set("ids", ids.join(","));
  } else if (sid) {
    qs.set("space_id", sid);
    qs.set("limit", "30");
  } else {
    qs.set("limit", "15");
  }
  updateUrl({ view: "galton", space: sid });

  try {
    const data = await apiGet(`/api/galton?${qs.toString()}`);
    state.galtonData = data.galton;
    if (data.lanes) state.lanes = data.lanes;
    if (data.slots) state.slots = data.slots;
    renderSummary();
    renderLegend();
    renderBoard();
    renderInspector();
    syncMobileChrome();
    if (isMobile()) closeMobileOverlays();
  } catch (err) {
    document.getElementById("summaryCard").innerHTML = `<div class="error-banner">${esc(err.message)}</div>`;
  }
}

export async function loadLogsForActive() {
  const tid = state.activeTask?.taskId || state.activeTaskId;
  if (!tid) return;
  if (state.logsTaskId === tid && state.logs !== null) {
    renderInspector();
    return;
  }
  try {
    const data = await apiGet(`/api/tasks/${encodeURIComponent(tid)}/logs?limit=200`);
    state.logs = data.logs || [];
    state.logsTaskId = tid;
    document.getElementById("logCountBadge").textContent = state.logs.length ? `(${state.logs.length})` : "";
    renderInspector();
  } catch {
    state.logs = [];
    state.logsTaskId = tid;
    renderInspector();
  }
}

export async function jumpTo(raw) {
  hideJumpDropdown();
  const target = parseJumpInput(raw);
  if (!target) return;
  if (target.kind === "space") {
    await openSpace(target.id);
  } else if (target.kind === "task") {
    await openTask(target.id);
  } else {
    try {
      await apiGet(`/api/tasks/${encodeURIComponent(target.id)}/plinko`);
      await openTask(target.id);
    } catch {
      await openSpace(target.id);
    }
  }
}
