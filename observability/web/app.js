/* Conclave Agent Plinko Observatory — Interactive Live Frontend */
(() => {
  "use strict";

  const ROLE_COLORS = {
    lead: "var(--chart-1)",
    "subagent-1": "var(--chart-2)",
    "subagent-2": "var(--chart-3)",
    "subagent-3": "var(--chart-5)",
    "run-b": "var(--chart-4)",
  };

  const SLOT_COLORS = {
    answer: "var(--success)",
    deliverable: "var(--chart-2)",
    interactive: "var(--chart-1)",
    approved_action: "var(--chart-5)",
    blocked: "var(--warning)",
    cancelled: "var(--destructive)",
  };

  // Crisp inline SVG micro-icons (zero system emojis)
  const SVG_ICONS = {
    play: `<svg viewBox="0 0 16 16" width="12" height="12" fill="currentColor"><path d="M4.2 2.8l9 5.2-9 5.2V2.8z"/></svg>`,
    pause: `<svg viewBox="0 0 16 16" width="12" height="12" fill="currentColor"><rect x="3.5" y="3" width="3.2" height="10" rx="1"/><rect x="9.3" y="3" width="3.2" height="10" rx="1"/></svg>`,
    sun: `<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="10" cy="10" r="3.6"/><path d="M10 2.4v1.8M10 15.8v1.8M2.4 10h1.8M15.8 10h1.8M4.6 4.6l1.3 1.3M14.1 14.1l1.3 1.3M15.4 4.6l-1.3 1.3M5.9 14.1l-1.3 1.3"/></svg>`,
    moon: `<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M16.4 12.2A6.8 6.8 0 0 1 7.8 3.6 6.8 6.8 0 1 0 16.4 12.2z"/></svg>`,
    lock: `<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="7" width="9" height="6.5" rx="1.5"/><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2"/></svg>`,
    branch: `<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="4.5" cy="3.5" r="1.5"/><circle cx="11.5" cy="5.5" r="1.5"/><circle cx="4.5" cy="12.5" r="1.5"/><path d="M4.5 5v6M11.5 7c0 2.5-3 3-7 3"/></svg>`,
    copy: `<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="5.5" y="5.5" width="7.5" height="8" rx="1.5"/><path d="M3.5 10.5H3a1.5 1.5 0 0 1-1.5-1.5V3A1.5 1.5 0 0 1 3 1.5h6A1.5 1.5 0 0 1 10.5 3v.5"/></svg>`,
    shield: `<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M8 1.8l5 2v4.1c0 3.1-2.1 5.4-5 6.3-2.9-.9-5-3.2-5-6.3V3.8l5-2z"/></svg>`,
    space: `<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="2.2" y="2.8" width="11.6" height="10.4" rx="2"/><path d="M2.2 6.2h11.6"/></svg>`,
  };

  // Vector paths for the 9 capability lane header icons (16x16 viewBox)
  const LANE_ICON_PATHS = [
    `<path d="M4.5 2.5h5l3 3v8a1 1 0 0 1-1 1h-7a1 1 0 0 1-1-1v-10a1 1 0 0 1 1-1z"/><path d="M9.5 2.5v3h3"/>`, // 0 Files & Docs
    `<ellipse cx="8" cy="4.2" rx="4.8" ry="1.8"/><path d="M3.2 4.2v7.6c0 1 2.1 1.8 4.8 1.8s4.8-.8 4.8-1.8V4.2"/><path d="M3.2 8c0 1 2.1 1.8 4.8 1.8s4.8-.8 4.8-1.8"/>`, // 1 Warehouse
    `<circle cx="6.2" cy="5.5" r="2"/><path d="M2.5 13c.4-2.1 2-3.2 3.7-3.2s3.3 1.1 3.7 3.2"/><circle cx="11.5" cy="6.2" r="1.5"/><path d="M11.5 9.8c1.1.2 2 .9 2.3 2.2"/>`, // 2 CRM
    `<circle cx="7.2" cy="7.2" r="4.2"/><path d="M10.4 10.4L13.5 13.5"/>`, // 3 Memory & Find
    `<rect x="2.2" y="3" width="11.6" height="10" rx="1.8"/><path d="M5 6.8l2 1.7-2 1.7M8.5 10.2h2.8"/>`, // 4 Python Sandbox
    `<rect x="2.5" y="2.8" width="11" height="10.4" rx="1.5"/><path d="M2.5 6.5h11M6.5 6.5v6.7"/>`, // 5 Office & Export
    `<rect x="2.5" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="9" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="2.5" y="9" width="4.5" height="4.5" rx="1"/><rect x="9" y="9" width="4.5" height="4.5" rx="1"/>`, // 6 Artifacts & Apps
    `<circle cx="4.5" cy="3.5" r="1.5"/><circle cx="11.5" cy="5.5" r="1.5"/><circle cx="4.5" cy="12.5" r="1.5"/><path d="M4.5 5v6M11.5 7c0 2.5-3 3-7 3"/>`, // 7 Delegate
    `<path d="M8 2.2l4.8 1.9v3.8c0 2.9-2 5-4.8 5.9-2.8-.9-4.8-3-4.8-5.9V4.1L8 2.2z"/>`, // 8 Actions & Gates
  ];

  const state = {
    lanes: [],
    slots: [],
    tasks: [],
    spaces: [],
    sidebarNav: "runs", // "runs" | "spaces"
    activeSpaceId: null,
    activeSpace: null,
    statusFilter: "all",
    searchQuery: "",
    checkedIds: new Set(),
    view: "single", // "single" | "compare" | "galton"
    activeTaskId: null,
    activeTask: null,
    comparePair: null,
    galtonData: null,
    logs: null,
    logsTaskId: null,
    logLevelFilter: "all",
    inspectorTab: "peg",
    foldLoops: true,
    visibleStep: null,
    selected: null,
    playing: false,
    playSpeedMs: 480,
    animTimer: null,
    animRaf: null,
    rippleTarget: null,
    autoRefresh: false,
    refreshTimer: null,
    mobileFitMode: false,
  };

  function isMobile() {
    return window.matchMedia("(max-width: 900px)").matches;
  }

  function closeMobileOverlays() {
    document.getElementById("sidebarDrawer")?.classList.remove("mobile-open");
    document.getElementById("inspectorSheet")?.classList.remove("mobile-open");
    document.getElementById("jumpShell")?.classList.remove("mobile-open");
    const bd = document.getElementById("mobileBackdrop");
    if (bd) bd.hidden = true;
  }

  function openMobileDrawer() {
    closeMobileOverlays();
    document.getElementById("sidebarDrawer")?.classList.add("mobile-open");
    const bd = document.getElementById("mobileBackdrop");
    if (bd) bd.hidden = false;
  }

  function openMobileSheet() {
    if (!isMobile()) return;
    closeMobileOverlays();
    document.getElementById("inspectorSheet")?.classList.add("mobile-open");
    const bd = document.getElementById("mobileBackdrop");
    if (bd) bd.hidden = false;
  }

  function openMobileSearch() {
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

  function syncMobileChrome() {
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
      const calls = sel.lane >= 0 && r.byLane.has(sel.lane) ? r.byLane.get(sel.lane) : r.turns.flatMap((t) => t.calls);
      const errs = calls.filter((c) => c.isError).length;
      const laneName = sel.lane >= 0 && state.lanes[sel.lane] ? state.lanes[sel.lane].name : "Reply";
      dockInsp.classList.toggle("has-err", errs > 0);
      dockInspLbl.textContent = `T${r.seqStart} · ${laneName}${errs ? ` (${errs} err)` : ""}`;
    } else {
      dockInsp.classList.remove("has-err");
      dockInspLbl.textContent = "Inspect run";
    }
  }

  function centerBoardOnLane(laneIdx) {
    if (!isMobile() || state.mobileFitMode || laneIdx < 0) return;
    const wrap = document.getElementById("boardWrap");
    if (!wrap || wrap.scrollWidth <= wrap.clientWidth) return;
    const ratio = (laneIdx + 0.5) / Math.max(1, state.lanes.length);
    const target = ratio * wrap.scrollWidth - wrap.clientWidth / 2;
    wrap.scrollTo({ left: Math.max(0, target), behavior: "smooth" });
  }

  // --- Formatting & Safety Helpers ---
  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtTokens(n) {
    n = Number(n || 0);
    if (n >= 1e6) return (n / 1e6).toFixed(2) + "M";
    if (n >= 1e3) return (n / 1e3).toFixed(1) + "k";
    return String(n);
  }

  function fmtCost(c) {
    c = Number(c || 0);
    if (c === 0) return "$0.00";
    return c >= 1 ? "$" + c.toFixed(2) : "$" + c.toFixed(3);
  }

  function fmtAgo(iso) {
    if (!iso) return "";
    const ms = Date.now() - new Date(iso).getTime();
    if (!Number.isFinite(ms) || ms < 0) return "";
    const mins = Math.floor(ms / 60000);
    if (mins < 1) return "now";
    if (mins < 60) return `${mins}m ago`;
    const hrs = Math.floor(mins / 60);
    if (hrs < 24) return `${hrs}h ago`;
    return `${Math.floor(hrs / 24)}d ago`;
  }

  async function apiGet(url) {
    const res = await fetch(url, { credentials: "same-origin" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function updateUrl(params) {
    const u = new URL(window.location.href);
    for (const k of ["task", "space", "view", "a", "b"]) u.searchParams.delete(k);
    if (state.activeSpaceId && !("space" in params)) {
      u.searchParams.set("space", state.activeSpaceId);
    }
    for (const [k, v] of Object.entries(params)) {
      if (v) u.searchParams.set(k, v);
    }
    window.history.replaceState({}, "", u.toString());
  }

  function parseJumpInput(raw) {
    const val = String(raw || "").trim();
    if (!val) return null;
    const urlSpace = val.match(/(?:\/(?:spaces?|s)\/|[?&]space=)([A-Za-z0-9._-]+)/i);
    if (urlSpace) return { kind: "space", id: urlSpace[1] };
    const urlTask = val.match(/(?:\/tasks?\/|[?&]task=)([A-Za-z0-9._-]+)/i);
    if (urlTask) return { kind: "task", id: urlTask[1] };
    if (/^(?:ps_|sp_|div[-_]|personal_)/i.test(val)) return { kind: "space", id: val };
    if (/^t_/i.test(val)) return { kind: "task", id: val };
    return { kind: "auto", id: val };
  }

  // --- Theme ---
  function initTheme() {
    const saved = localStorage.getItem("conclave_obs_theme");
    const theme = saved || (window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
    document.documentElement.setAttribute("data-theme", theme);
    document.getElementById("btnTheme").innerHTML = theme === "light" ? SVG_ICONS.moon : SVG_ICONS.sun;
    document.getElementById("playIcon").innerHTML = SVG_ICONS.play;
    const dpi = document.getElementById("dockPlayIcon");
    if (dpi) dpi.innerHTML = SVG_ICONS.play;
  }

  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || "dark";
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("conclave_obs_theme", next);
    document.getElementById("btnTheme").innerHTML = next === "light" ? SVG_ICONS.moon : SVG_ICONS.sun;
  }

  // --- Row / Loop Folding ---
  function buildRows(task, foldLoops) {
    const rows = [];
    for (const tr of task.turns || []) {
      const byLane = new Map();
      for (const c of tr.calls || []) {
        if (!byLane.has(c.lane)) byLane.set(c.lane, []);
        byLane.get(c.lane).push(c);
      }
      const lanesHit = Array.from(byLane.keys()).sort((a, b) => a - b);
      const prev = rows[rows.length - 1];
      const canFold =
        foldLoops &&
        prev &&
        prev.role === tr.role &&
        lanesHit.length === 1 &&
        prev.lanesHit.length === 1 &&
        prev.lanesHit[0] === lanesHit[0] &&
        lanesHit[0] !== 7;

      if (canFold) {
        prev.turns.push(tr);
        prev.seqEnd = tr.seq;
        prev.tokens += tr.tokens;
        prev.inTokens += tr.inTokens || 0;
        prev.outTokens += tr.outTokens || 0;
        prev.cacheRead += tr.cacheRead || 0;
        prev.cost += tr.cost;
        prev.foldCount += 1;
        const lane = lanesHit[0];
        prev.byLane.set(lane, (prev.byLane.get(lane) || []).concat(byLane.get(lane)));
      } else {
        rows.push({
          rowIdx: rows.length,
          seqStart: tr.seq,
          seqEnd: tr.seq,
          role: tr.role,
          convId: tr.convId,
          turns: [tr],
          lanesHit,
          byLane,
          tokens: tr.tokens,
          inTokens: tr.inTokens || 0,
          outTokens: tr.outTokens || 0,
          cacheRead: tr.cacheRead || 0,
          cost: tr.cost,
          foldCount: 1,
          isFinal: lanesHit.length === 0,
        });
      }
    }
    return rows;
  }

  function defaultSelection(rows) {
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      for (const l of r.lanesHit) {
        if ((r.byLane.get(l) || []).some((c) => c.isError)) {
          return { type: "peg", rowIdx: i, lane: l };
        }
      }
    }
    return { type: "peg", rowIdx: 0, lane: rows[0]?.lanesHit[0] ?? -1 };
  }

  // --- Data Loading ---
  async function loadSpaces() {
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

  async function loadTasks(selectFirstIfNone = false) {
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

  async function openSpace(spaceId, opts = {}) {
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
          document.getElementById("summaryCard").innerHTML = `<div class="empty-state">No matching agent runs in <code>${esc(spaceId)}</code>.</div>`;
          document.getElementById("boardWrap").innerHTML = `<div class="empty-state">Try clearing the status filter above.</div>`;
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

  async function clearSpaceScope() {
    state.activeSpaceId = null;
    state.activeSpace = null;
    state.checkedIds.clear();
    renderSpaceBanner();
    updateUrl({ task: state.activeTaskId });
    await loadTasks(false);
  }

  async function openTask(taskId, opts = {}) {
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
      document.getElementById("boardWrap").innerHTML = `<div class="empty-state">Could not load task <code>${esc(taskId)}</code>.</div>`;
    }
  }

  async function openCompare(aId, bId) {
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

  async function openGalton(ids, spaceIdOverride = null) {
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

  async function loadLogsForActive() {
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

  async function jumpTo(raw) {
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

  // --- Command Jump Autocomplete ---
  function renderJumpDropdown(query) {
    const dd = document.getElementById("jumpDropdown");
    const q = (query || "").trim().toLowerCase();
    const spaceHits = state.spaces
      .filter((s) => !q || s.spaceId.toLowerCase().includes(q) || s.name.toLowerCase().includes(q))
      .slice(0, 5);
    const taskHits = state.tasks
      .filter((t) => !q || t.taskId.toLowerCase().includes(q) || (t.prompt || "").toLowerCase().includes(q) || t.spaceName.toLowerCase().includes(q))
      .slice(0, 5);

    if (!spaceHits.length && !taskHits.length) {
      dd.innerHTML = `<div class="empty-state" style="padding:12px">Press <strong>Enter</strong> to look up <code>${esc(query)}</code> directly.</div>`;
      dd.hidden = false;
      return;
    }

    let html = "";
    if (spaceHits.length) {
      html += `<div class="jd-group">Spaces</div>`;
      html += spaceHits
        .map(
          (s) => `
          <div class="jd-item" data-jump-kind="space" data-jump-id="${esc(s.spaceId)}">
            <div class="jd-main">
              <span class="jd-title">${esc(s.name)}</span>
              <span class="jd-sub">${esc(s.spaceId)} · ${esc(s.kind)}</span>
            </div>
            <span class="jd-tag">${s.rootTaskCount} run${s.rootTaskCount === 1 ? "" : "s"}</span>
          </div>`
        )
        .join("");
    }
    if (taskHits.length) {
      html += `<div class="jd-group">Agent Runs</div>`;
      html += taskHits
        .map(
          (t) => `
          <div class="jd-item" data-jump-kind="task" data-jump-id="${esc(t.taskId)}">
            <div class="jd-main">
              <span class="jd-title">${esc(t.prompt || t.spaceName)}</span>
              <span class="jd-sub">${esc(t.taskId)} · ${esc(t.spaceName)}</span>
            </div>
            <span class="jd-tag">${t.turns}t · ${fmtCost(t.cost)}</span>
          </div>`
        )
        .join("");
    }
    dd.innerHTML = html;
    dd.hidden = false;

    dd.querySelectorAll(".jd-item").forEach((item) => {
      item.addEventListener("mousedown", (e) => {
        e.preventDefault();
        const kind = item.dataset.jumpKind;
        const id = item.dataset.jumpId;
        document.getElementById("jumpInput").value = id;
        hideJumpDropdown();
        if (kind === "space") void openSpace(id);
        else void openTask(id);
      });
    });
  }

  function hideJumpDropdown() {
    document.getElementById("jumpDropdown").hidden = true;
  }

  // --- Sidebar Rendering ---
  function updateSidebarNavUI() {
    document.querySelectorAll("#sidebarNav .nav-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.nav === state.sidebarNav);
    });
    document.getElementById("statusPills").style.display = state.sidebarNav === "runs" ? "flex" : "none";
  }

  function renderSpaceBanner() {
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
    document.getElementById("btnSpaceGalton").addEventListener("click", () => void openGalton(null, sp.spaceId));
    document.getElementById("btnSpaceCompare").addEventListener("click", () => {
      if (harnessTasks.length >= 2) void openCompare(harnessTasks[0].taskId, harnessTasks[1].taskId);
    });
  }

  function renderSelectionBar() {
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

  function renderSidebarList() {
    const el = document.getElementById("sidebarList");
    renderSpaceBanner();
    renderSelectionBar();

    if (state.sidebarNav === "spaces") {
      if (!state.spaces.length) {
        el.innerHTML = `<div class="empty-state">No spaces with agent runs found.</div>`;
        return;
      }
      el.innerHTML = state.spaces
        .map((s) => {
          const active = state.activeSpaceId === s.spaceId;
          return `
            <div class="space-row ${active ? "active" : ""}" data-sid="${esc(s.spaceId)}">
              <div class="sr-top">
                <span class="sr-name">${esc(s.name)}</span>
                <span class="sr-count">${s.rootTaskCount} run${s.rootTaskCount === 1 ? "" : "s"}</span>
              </div>
              <div class="sr-meta">
                <span>${esc(s.spaceId)}</span>
                <span>·</span>
                <span>${esc(s.kind)}</span>
                ${s.lastRunAt ? `<span>· ${esc(fmtAgo(s.lastRunAt))}</span>` : ""}
              </div>
            </div>
          `;
        })
        .join("");
      el.querySelectorAll(".space-row").forEach((row) => {
        row.addEventListener("click", () => void openSpace(row.dataset.sid, { keepDrawerOpen: true }));
      });
      return;
    }

    if (!state.tasks.length) {
      el.innerHTML = `<div class="empty-state">No matching runs found.</div>`;
      return;
    }

    el.innerHTML = state.tasks
      .map((t) => {
        const active = state.view === "single" && state.activeTaskId === t.taskId;
        const checked = state.checkedIds.has(t.taskId);
        const dotCls = ["done", "running", "queued", "cancelled", "failed", "error"].includes(t.status)
          ? t.status
          : "other";
        const label = t.prompt || `${t.purpose} · ${t.spaceName}`;
        return `
          <div class="task-row ${active ? "active" : ""}" data-tid="${esc(t.taskId)}">
            <input class="task-check" type="checkbox" data-check="${esc(t.taskId)}" ${checked ? "checked" : ""} aria-label="Select run" />
            <div style="min-width:0">
              <div class="tr-top">
                <div class="tr-title-wrap">
                  <span class="status-dot ${dotCls}" title="${esc(t.status)}"></span>
                  <span class="tr-prompt">${esc(label)}</span>
                </div>
                <div class="tr-right">
                  <span class="tr-cost">${fmtCost(t.cost)}</span>
                  <span class="tr-time">${esc(fmtAgo(t.createdAt))}</span>
                </div>
              </div>
              <div class="tr-sub">
                <span class="tr-id">${esc(t.taskId.slice(0, 12))}</span>
                ${!state.activeSpaceId ? `<span class="tr-chip">${esc(t.spaceName.slice(0, 16))}</span>` : ""}
                <span class="tr-chip">${t.hasHarness ? `${t.turns}t · ${t.calls}c` : "no transcript"}</span>
                ${t.errors > 0 ? `<span class="tr-chip err">${t.errors} err</span>` : ""}
                ${t.childCount > 0 ? `<span class="tr-chip sub">${SVG_ICONS.branch}${t.childCount}</span>` : ""}
                ${t.denyCount > 0 ? `<span class="tr-chip warn">${SVG_ICONS.lock}${t.denyCount}</span>` : ""}
              </div>
              ${
                (t.children || []).length > 0
                  ? `<div class="tr-children">${t.children
                      .map((c) => `<span class="tr-child" title="${esc(c.taskId)} (${esc(c.status)})">${esc(c.agentRole)} · ${esc(c.taskId.slice(0, 10))}</span>`)
                      .join("")}</div>`
                  : ""
              }
            </div>
          </div>
        `;
      })
      .join("");

    el.querySelectorAll(".task-check").forEach((cb) => {
      cb.addEventListener("click", (e) => {
        e.stopPropagation();
        const tid = cb.dataset.check;
        if (cb.checked) state.checkedIds.add(tid);
        else state.checkedIds.delete(tid);
        renderSelectionBar();
      });
    });

    el.querySelectorAll(".task-row").forEach((row) => {
      row.addEventListener("click", () => void openTask(row.dataset.tid));
    });
  }

  function updateModeButtons() {
    document.querySelectorAll("#modeSwitch .seg, #mobileModeSwitch .seg").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === state.view);
    });
  }

  // --- Summary Card ---
  function renderSummary() {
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

  function renderLegend() {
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
    if (roles.includes("subagent-1")) html += `<span class="leg-item"><span class="leg-dot" style="background:var(--chart-2)"></span>Sub 1</span>`;
    if (roles.includes("subagent-2")) html += `<span class="leg-item"><span class="leg-dot" style="background:var(--chart-3)"></span>Sub 2</span>`;
    html += `<span class="leg-item"><span class="leg-ring"></span>Error</span>`;
    html += `<span class="leg-item"><span class="leg-lock"></span>Locked</span>`;
    el.innerHTML = html;
  }

  // --- SVG Geometry & Hover Tooltip ---
  const W = 744;
  const LEFT_M = 48;
  const RIGHT_M = 66;
  const PLAY_W = W - LEFT_M - RIGHT_M;

  function laneX(i) {
    const colW = PLAY_W / Math.max(1, state.lanes.length);
    return LEFT_M + colW * (i + 0.5);
  }

  function slotX(slotId) {
    const idx = Math.max(0, state.slots.findIndex((s) => s.id === slotId));
    const sw = PLAY_W / Math.max(1, state.slots.length);
    return LEFT_M + sw * (idx + 0.5);
  }

  function bezierArc(x1, y1, x2, y2) {
    const dy = y2 - y1;
    const c1y = y1 + dy * 0.46;
    const c2y = y2 - dy * 0.42;
    const dx = Math.abs(x2 - x1) < 1 ? 11 : 0;
    return `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1 + dx).toFixed(1)} ${c1y.toFixed(1)}, ${(x2 - dx).toFixed(1)} ${c2y.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
  }

  function showTooltip(evt, html) {
    const tt = document.getElementById("pegTooltip");
    const stageRect = document.querySelector(".board-stage").getBoundingClientRect();
    const x = Math.max(95, Math.min(stageRect.width - 95, evt.clientX - stageRect.left));
    const y = Math.max(46, evt.clientY - stageRect.top);
    tt.style.left = `${x}px`;
    tt.style.top = `${y}px`;
    tt.innerHTML = html;
    tt.hidden = false;
  }

  function hideTooltip() {
    document.getElementById("pegTooltip").hidden = true;
  }

  // --- Render Single Task Plinko Board ---
  function renderSingleBoard(task) {
    hideTooltip();
    const rows = buildRows(task, state.foldLoops);
    if (!rows.length) {
      document.getElementById("boardWrap").innerHTML = `
        <div class="empty-state">
          <strong>No harness transcript on disk for <code>${esc(task.taskId)}</code></strong><br>
          Status: <code>${esc(task.status)}</code> · Purpose: <code>${esc(task.purpose)}</code>${task.durationSec != null ? ` · Duration: ${task.durationSec}s` : ""}<br>
          <span style="font-size:11px">This task either ran without a Pi Durable harness file or was pruned from <code>.conclave/harness/</code>.</span>
        </div>`;
      return;
    }

    const colW = PLAY_W / state.lanes.length;
    const maxStep = rows.length;
    const curStep = state.visibleStep === null ? maxStep : Math.min(state.visibleStep, maxStep);
    const effectiveSel = state.selected || defaultSelection(rows);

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

    // Count total hits per lane for header badges
    const laneCounts = Array(state.lanes.length).fill(0);
    for (const r of rows) {
      for (const [l, cs] of r.byLane.entries()) laneCounts[l] += cs.length;
    }

    const HEADER_H = 74;
    const HOPPER_H = 38;
    const ROW_H = rows.length > 24 ? 32 : rows.length > 13 ? 38 : 44;
    const BOARD_TOP = HEADER_H + HOPPER_H;
    const BOARD_H = rows.length * ROW_H + 22;
    const SLOT_TOP = BOARD_TOP + BOARD_H;
    const SLOT_H = 58;
    const TOTAL_H = SLOT_TOP + SLOT_H + 10;

    const rowY = (idx) => BOARD_TOP + 18 + idx * ROW_H;
    const maxRowTokens = Math.max(1, ...rows.map((r) => r.tokens));
    const midX = LEFT_M + PLAY_W / 2;

    const lastPosByRole = {};
    const delegateOriginByRole = {};
    let nextSubIdx = 1;
    const edges = [];
    const rowSpecialNode = new Map();

    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      const y = rowY(i);
      const color = ROLE_COLORS[r.role] || "var(--chart-1)";

      let sources = lastPosByRole[r.role];
      if (!sources) {
        if (r.role === "lead") sources = [{ x: midX, y: HEADER_H + 17 }];
        else if (delegateOriginByRole[r.role]) sources = [delegateOriginByRole[r.role]];
        else sources = [{ x: laneX(7), y: Math.max(BOARD_TOP, y - ROW_H) }];
      }

      let targets;
      if (r.isFinal && r.role !== "lead") {
        const retX = laneX(7);
        targets = [{ x: retX, y, lane: -2 }];
        rowSpecialNode.set(i, { x: retX, y, label: "↩ report", color });
      } else if (r.isFinal && r.role === "lead") {
        const sx = slotX(task.outcomeSlot);
        targets = [{ x: sx, y, lane: -1 }];
        rowSpecialNode.set(i, { x: sx, y, label: "reply", color });
      } else {
        targets = r.lanesHit.map((l) => ({ x: laneX(l), y, lane: l }));
      }

      if (sources.length > 1 && targets.length > 1) {
        const cx = sources.reduce((s, p) => s + p.x, 0) / sources.length;
        const cy = sources[0].y + (y - sources[0].y) * 0.36;
        for (const s of sources) edges.push({ step: i + 1, color, x1: s.x, y1: s.y, x2: cx, y2: cy, dashed: false });
        for (const t of targets) edges.push({ step: i + 1, color, x1: cx, y1: cy, x2: t.x, y2: t.y, dashed: false });
      } else {
        for (const s of sources) {
          for (const t of targets) {
            const isFork = r.role !== "lead" && !lastPosByRole[r.role];
            edges.push({ step: i + 1, color, x1: s.x, y1: s.y, x2: t.x, y2: t.y, dashed: isFork });
          }
        }
      }

      if (r.isFinal && r.role === "lead") {
        edges.push({ step: i + 1, color, x1: targets[0].x, y1: y, x2: slotX(task.outcomeSlot), y2: SLOT_TOP + 17, dashed: false });
      }

      if (r.isFinal && r.role !== "lead") {
        const nextLeadIdx = rows.findIndex((nr, idx) => idx > i && nr.role === "lead");
        if (nextLeadIdx !== -1) {
          const nl = rows[nextLeadIdx];
          const nx = nl.isFinal ? slotX(task.outcomeSlot) : laneX(nl.lanesHit[0]);
          edges.push({ step: nextLeadIdx + 1, color, x1: targets[0].x, y1: y, x2: nx, y2: rowY(nextLeadIdx), dashed: true });
        }
      }

      if (r.byLane.has(7)) {
        const delCalls = r.byLane.get(7).length;
        for (let k = 0; k < delCalls; k++) {
          delegateOriginByRole[`subagent-${nextSubIdx++}`] = { x: laneX(7), y };
        }
      }
      lastPosByRole[r.role] = targets;
    }

    const hasLeadFinal = rows.some((r) => r.role === "lead" && r.isFinal);
    if (!hasLeadFinal && lastPosByRole["lead"]) {
      const sx = slotX(task.outcomeSlot);
      const dropCol = SLOT_COLORS[task.outcomeSlot] || "var(--chart-1)";
      for (const s of lastPosByRole["lead"]) {
        edges.push({ step: maxStep, color: dropCol, x1: s.x, y1: s.y, x2: sx, y2: SLOT_TOP + 17, dashed: true });
      }
      // Also connect any in-flight subagents that were aborted without returning
      if (task.outcomeSlot === "cancelled") {
        for (const [role, positions] of Object.entries(lastPosByRole)) {
          if (role === "lead") continue;
          const subReturned = rows.some((r) => r.role === role && r.isFinal);
          if (!subReturned && positions.length) {
            const p = positions[0];
            edges.push({ step: maxStep, color: ROLE_COLORS[role] || dropCol, x1: p.x, y1: p.y, x2: sx, y2: SLOT_TOP + 17, dashed: true });
          }
        }
      }
    }

    let svg = `<svg class="plinko" viewBox="0 0 ${W} ${TOTAL_H}" xmlns="http://www.w3.org/2000/svg">`;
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

    // Recessed Plinko board surface
    svg += `<rect x="${LEFT_M}" y="${BOARD_TOP - 4}" width="${PLAY_W}" height="${BOARD_H + 4}" rx="10" fill="var(--board-bg)" stroke="var(--border-strong)" stroke-width="1" />`;

    // Lane Headers + Columns
    for (let c = 0; c < state.lanes.length; c++) {
      const lane = state.lanes[c];
      const x0 = LEFT_M + c * colW;
      const cx = laneX(c);
      const isLocked = Boolean((task.deniedLanes || {})[String(c)]);
      const hits = laneCounts[c];

      if (isLocked) {
        svg += `<rect x="${x0 + 3}" y="${BOARD_TOP}" width="${colW - 6}" height="${BOARD_H - 2}" rx="5" fill="url(#lockHatch)" stroke="var(--warning)" stroke-opacity="0.28" stroke-dasharray="3 3" />`;
      }
      if (c > 0) {
        svg += `<line x1="${x0}" y1="${BOARD_TOP + 2}" x2="${x0}" y2="${SLOT_TOP}" stroke="var(--border)" stroke-width="0.75" />`;
      }

      const headFill = isLocked ? "var(--warning)" : hits > 0 ? "var(--fg)" : "var(--muted)";
      const iconCol = isLocked ? "var(--warning)" : hits > 0 ? "var(--primary)" : "var(--muted)";
      const pillBg = isLocked
        ? "color-mix(in srgb, var(--warning) 11%, transparent)"
        : hits > 0
          ? "color-mix(in srgb, var(--primary) 8%, transparent)"
          : "transparent";
      const pillBorder = isLocked
        ? "color-mix(in srgb, var(--warning) 38%, transparent)"
        : hits > 0
          ? "color-mix(in srgb, var(--primary) 24%, transparent)"
          : "transparent";

      svg += `<g class="lane-header-click" data-action="lane" data-lane="${c}">`;
      svg += `<rect x="${x0 + 3}" y="4" width="${colW - 6}" height="${HEADER_H - 10}" rx="8" fill="${pillBg}" stroke="${pillBorder}" />`;
      // Crisp 14px vector icon centered at top of lane header
      svg += `<g transform="translate(${cx - 7}, 9) scale(0.875)" fill="none" stroke="${iconCol}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${LANE_ICON_PATHS[c] || ""}</g>`;
      svg += `<text x="${cx}" y="35" text-anchor="middle" font-size="9.2" font-weight="600" fill="${headFill}">${esc(lane.short[0])}</text>`;
      svg += `<text x="${cx}" y="46" text-anchor="middle" font-size="9.2" font-weight="600" fill="${headFill}">${esc(lane.short[1])}</text>`;
      if (isLocked) {
        svg += `<text x="${cx}" y="58" text-anchor="middle" font-family="var(--font-mono)" font-size="7.6" font-weight="700" fill="var(--warning)">LOCKED</text>`;
      } else if (hits > 0) {
        svg += `<text x="${cx}" y="58" text-anchor="middle" font-family="var(--font-mono)" font-size="8" font-weight="600" fill="var(--primary)">${hits} call${hits === 1 ? "" : "s"}</text>`;
      }
      svg += `</g>`;
    }

    // Top Hopper Funnel
    svg += `<path d="M ${midX - 54} ${HEADER_H - 1} L ${midX + 54} ${HEADER_H - 1} L ${midX + 19} ${BOARD_TOP - 4} L ${midX - 19} ${BOARD_TOP - 4} Z" fill="url(#hopperGrad)" stroke="var(--border-strong)" stroke-width="1" />`;

    // Scalloped Plinko side walls
    for (let i = 0; i < rows.length; i++) {
      const y = rowY(i);
      if (i % 2 === 1) {
        svg += `<path d="M ${LEFT_M} ${y - 8} Q ${LEFT_M + 8} ${y} ${LEFT_M} ${y + 8}" fill="var(--border-strong)" fill-opacity="0.55" />`;
        svg += `<path d="M ${LEFT_M + PLAY_W} ${y - 8} Q ${LEFT_M + PLAY_W - 8} ${y} ${LEFT_M + PLAY_W} ${y + 8}" fill="var(--border-strong)" fill-opacity="0.55" />`;
      }
    }

    // Rows, labels, Galton deflector pins, right token bars
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      const y = rowY(i);
      const active = i + 1 <= curStep;
      const isSelRow = effectiveSel && effectiveSel.rowIdx === i;
      const roleColor = ROLE_COLORS[r.role] || "var(--muted)";

      svg += `<g opacity="${active ? 1 : 0.22}">`;
      svg += `<rect class="row-band" data-action="row" data-row="${i}" x="${LEFT_M + 2}" y="${y - ROW_H / 2 + 2}" width="${PLAY_W - 4}" height="${ROW_H - 4}" rx="6" fill="${isSelRow ? "color-mix(in srgb, var(--primary) 8%, transparent)" : "transparent"}" />`;
      const lbl = r.foldCount > 1 ? `T${r.seqStart}–${r.seqEnd}` : `T${r.seqStart}`;
      svg += `<text x="${LEFT_M - 9}" y="${y + 3.2}" text-anchor="end" font-family="var(--font-mono)" font-size="9.5" font-weight="${isSelRow ? "700" : "500"}" fill="${r.role === "lead" ? "var(--muted)" : roleColor}">${lbl}</text>`;

      const barW = Math.max(4, Math.round((r.tokens / maxRowTokens) * 44));
      const barX = LEFT_M + PLAY_W + 9;
      svg += `<rect x="${barX}" y="${y - 5}" width="${barW}" height="5.5" rx="2.75" fill="${roleColor}" fill-opacity="0.72" />`;
      svg += `<text x="${barX}" y="${y + 9.5}" font-family="var(--font-mono)" font-size="8.5" fill="var(--muted)">${fmtTokens(r.tokens)}</text>`;

      if (i < rows.length - 1) {
        const dy = y + ROW_H / 2;
        for (let c = 0; c < state.lanes.length - 1; c++) {
          const px = LEFT_M + (c + 1) * colW;
          svg += `<polygon points="${px},${dy - 2.4} ${px + 2.6},${dy + 2} ${px - 2.6},${dy + 2}" fill="var(--border-strong)" fill-opacity="0.65" />`;
        }
      }
      svg += `</g>`;
    }

    // Splines
    for (const e of edges) {
      if (e.step > curStep) continue;
      const isLatest = state.visibleStep !== null && e.step === curStep;
      const strokeW = isLatest ? 3.2 : e.dashed ? 1.8 : 2.4;
      const op = isLatest ? 0.96 : e.dashed ? 0.75 : 0.8;
      const d = bezierArc(e.x1, e.y1, e.x2, e.y2);
      svg += `<path d="${d}" fill="none" stroke="${e.color}" stroke-width="${strokeW + 4.5}" stroke-opacity="0.11" stroke-linecap="round" />`;
      svg += `<path d="${d}" fill="none" stroke="${e.color}" stroke-width="${strokeW}" stroke-opacity="${op}" stroke-linecap="round" ${e.dashed ? 'stroke-dasharray="4 3"' : ""} />`;
    }

    // Hopper IN puck (cleanly on top of exiting arcs)
    svg += `<circle cx="${midX}" cy="${HEADER_H + 17}" r="9.5" fill="var(--chart-1)" stroke="var(--surface)" stroke-width="2" filter="url(#puckGlow)" />`;
    svg += `<text x="${midX}" y="${HEADER_H + 20}" text-anchor="middle" font-family="var(--font-mono)" font-size="7.5" font-weight="800" fill="#ffffff">IN</text>`;

    // Parallel sync bars
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      if (i + 1 > curStep || r.lanesHit.length < 2) continue;
      const y = rowY(i);
      const col = ROLE_COLORS[r.role] || "var(--chart-1)";
      svg += `<line x1="${laneX(r.lanesHit[0])}" y1="${y}" x2="${laneX(r.lanesHit[r.lanesHit.length - 1])}" y2="${y}" stroke="${col}" stroke-opacity="0.28" stroke-width="2" stroke-dasharray="2 3" />`;
    }

    // Pegs
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      const y = rowY(i);
      const active = i + 1 <= curStep;
      const roleColor = ROLE_COLORS[r.role] || "var(--chart-1)";

      for (let c = 0; c < state.lanes.length; c++) {
        const cx = laneX(c);
        const isLocked = Boolean((task.deniedLanes || {})[String(c)]);
        const calls = r.byLane.get(c);
        const isHit = active && calls && calls.length > 0;
        const isSelected = effectiveSel && effectiveSel.rowIdx === i && effectiveSel.lane === c;

        if (isHit) {
          const callCount = calls.length;
          const errCount = calls.filter((x) => x.isError).length;
          const hasGate = calls.some((x) => x.name === "conclave__start_session" || x.name.startsWith("actions__"));
          const rad = Math.min(13.5, 8.5 + Math.log2(callCount + 1) * 2.0);

          svg += `<g class="peg-hit" data-action="peg" data-row="${i}" data-lane="${c}">`;
          svg += `<circle cx="${cx}" cy="${y}" r="16" fill="transparent" />`;
          if (isSelected) svg += `<circle cx="${cx}" cy="${y}" r="${rad + 5.5}" fill="none" stroke="var(--ring)" stroke-width="2" />`;
          if (state.rippleTarget && state.rippleTarget.rowIdx === i && state.rippleTarget.lane === c) {
            svg += `<circle class="puck-ripple" cx="${cx}" cy="${y}" r="9" fill="none" stroke="${roleColor}" />`;
          }
          if (r.foldCount > 1) {
            svg += `<circle cx="${cx}" cy="${y}" r="${rad + 3.6}" fill="none" stroke="${roleColor}" stroke-width="1.5" stroke-dasharray="3 2" />`;
          }
          if (errCount > 0) {
            svg += `<circle cx="${cx}" cy="${y}" r="${rad + 2.8}" fill="none" stroke="var(--destructive)" stroke-width="2.2" />`;
          }
          if (hasGate) {
            const s = rad + 1;
            svg += `<polygon class="peg-core" points="${cx},${y - s} ${cx + s},${y} ${cx},${y + s} ${cx - s},${y}" fill="var(--chart-5)" stroke="var(--board-bg)" stroke-width="2" />`;
          } else {
            svg += `<circle class="peg-core" cx="${cx}" cy="${y}" r="${rad}" fill="${roleColor}" stroke="var(--board-bg)" stroke-width="2" />`;
          }
          const innerTxt = r.foldCount > 1 ? `×${callCount}` : callCount > 1 ? String(callCount) : "";
          if (innerTxt) {
            svg += `<text x="${cx}" y="${y + 3.2}" text-anchor="middle" font-family="var(--font-mono)" font-size="8.5" font-weight="700" fill="#ffffff">${innerTxt}</text>`;
          }
          if (errCount > 0) {
            svg += `<circle cx="${cx + rad - 1}" cy="${y - rad + 1}" r="4.8" fill="var(--destructive)" stroke="var(--board-bg)" stroke-width="1.4" />`;
            svg += `<text x="${cx + rad - 1}" y="${y - rad + 3.7}" text-anchor="middle" font-size="7.5" font-weight="800" fill="#ffffff">!</text>`;
          }
          svg += `</g>`;
        } else if (isLocked) {
          svg += `<g class="peg-locked" data-action="locked" data-row="${i}" data-lane="${c}" opacity="${active ? 0.78 : 0.28}">`;
          svg += `<circle cx="${cx}" cy="${y}" r="13" fill="transparent" />`;
          svg += `<line x1="${cx - 2.6}" y1="${y - 2.6}" x2="${cx + 2.6}" y2="${y + 2.6}" stroke="var(--warning)" stroke-width="1.4" stroke-linecap="round" />`;
          svg += `<line x1="${cx + 2.6}" y1="${y - 2.6}" x2="${cx - 2.6}" y2="${y + 2.6}" stroke="var(--warning)" stroke-width="1.4" stroke-linecap="round" />`;
          svg += `</g>`;
        } else {
          svg += `<g class="peg-unhit" data-action="unhit" data-row="${i}" data-lane="${c}" opacity="${active ? 1 : 0.32}">`;
          svg += `<circle cx="${cx}" cy="${y}" r="12" fill="transparent" />`;
          svg += `<circle class="dot-core" cx="${cx}" cy="${y}" r="${isSelected ? 4.8 : 2.7}" fill="${isSelected ? "var(--ring)" : "var(--muted)"}" fill-opacity="${isSelected ? 0.92 : 0.32}" />`;
          svg += `</g>`;
        }
      }

      const spec = rowSpecialNode.get(i);
      if (spec && active) {
        const pw = 56, ph = 19;
        const isSelSpec = effectiveSel && effectiveSel.rowIdx === i && effectiveSel.lane < 0;
        svg += `<g class="peg-hit" data-action="row" data-row="${i}">`;
        svg += `<rect class="peg-core" x="${spec.x - pw / 2}" y="${spec.y - ph / 2}" width="${pw}" height="${ph}" rx="9.5" fill="${spec.color}" stroke="${isSelSpec ? "var(--ring)" : "var(--board-bg)"}" stroke-width="${isSelSpec ? 2.2 : 1.8}" />`;
        svg += `<text x="${spec.x}" y="${spec.y + 3.2}" text-anchor="middle" font-size="8.5" font-weight="700" fill="#ffffff">${esc(spec.label)}</text>`;
        svg += `</g>`;
      }
    }

    // Recessed Bottom Prize Slots
    const sw = PLAY_W / state.slots.length;
    const landed = curStep >= maxStep;
    for (let s = 0; s < state.slots.length; s++) {
      const sl = state.slots[s];
      const sc = SLOT_COLORS[sl.id] || "var(--primary)";
      const x0 = LEFT_M + s * sw;
      const cx = x0 + sw / 2;
      const isHitSlot = landed && sl.id === task.outcomeSlot;

      // Vertical Plinko divider fins
      svg += `<line x1="${x0}" y1="${SLOT_TOP - 3}" x2="${x0}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" stroke-linecap="round" />`;
      if (s === state.slots.length - 1) {
        svg += `<line x1="${x0 + sw}" y1="${SLOT_TOP - 3}" x2="${x0 + sw}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" stroke-linecap="round" />`;
      }
      svg += `<rect x="${x0 + 4}" y="${SLOT_TOP + 3}" width="${sw - 8}" height="${SLOT_H - 6}" rx="8"
        fill="${isHitSlot ? `color-mix(in srgb, ${sc} 16%, var(--board-bg))` : "var(--bg-subtle)"}"
        stroke="${isHitSlot ? sc : "var(--border)"}" stroke-width="${isHitSlot ? 1.8 : 0.9}" />`;
      if (isHitSlot) {
        svg += `<circle cx="${cx}" cy="${SLOT_TOP + 17}" r="6.8" fill="${sc}" stroke="var(--surface)" stroke-width="1.8" filter="url(#puckGlow)" />`;
      }
      svg += `<text x="${cx}" y="${SLOT_TOP + (isHitSlot ? 36 : 29)}" text-anchor="middle" font-size="9.5" font-weight="${isHitSlot ? "700" : "600"}" fill="${isHitSlot ? "var(--fg)" : "var(--muted)"}">${esc(sl.label)}</text>`;
      svg += `<text x="${cx}" y="${SLOT_TOP + (isHitSlot ? 47 : 41)}" text-anchor="middle" font-size="8" fill="var(--muted)">${esc(sl.sub)}</text>`;
    }

    svg += `</svg>`;
    document.getElementById("boardWrap").innerHTML = svg;

    // Bind click + live hover tooltip handlers
    document.querySelectorAll('[data-action="peg"]').forEach((el) => {
      const rIdx = Number(el.dataset.row);
      const lIdx = Number(el.dataset.lane);
      el.addEventListener("mouseenter", (evt) => {
        const r = rows[rIdx];
        const calls = r?.byLane.get(lIdx) || [];
        const errs = calls.filter((c) => c.isError).length;
        const uniqueTools = [...new Set(calls.map((c) => c.name))].slice(0, 3).join(", ");
        showTooltip(
          evt,
          `<div class="pt-head"><span>${r.foldCount > 1 ? `T${r.seqStart}–${r.seqEnd}` : `Turn ${r.seqStart}`} · ${esc(state.lanes[lIdx].name)}</span></div>
           <div class="pt-meta">${calls.length} call${calls.length === 1 ? "" : "s"}${errs ? ` · <span style="color:var(--destructive)">${errs} err</span>` : ""} · ${fmtTokens(r.tokens)} tok · ${fmtCost(r.cost)}</div>
           <div class="pt-tools">${esc(uniqueTools)}</div>`
        );
      });
      el.addEventListener("mousemove", (evt) => {
        const tt = document.getElementById("pegTooltip");
        if (!tt.hidden) {
          const sr = document.querySelector(".board-stage").getBoundingClientRect();
          tt.style.left = `${Math.max(95, Math.min(sr.width - 95, evt.clientX - sr.left))}px`;
          tt.style.top = `${Math.max(46, evt.clientY - sr.top)}px`;
        }
      });
      el.addEventListener("mouseleave", hideTooltip);
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        state.selected = { type: "peg", rowIdx: rIdx, lane: lIdx };
        renderBoard();
        renderInspector();
        syncMobileChrome();
        openMobileSheet();
      });
    });

    document.querySelectorAll('[data-action="unhit"]').forEach((el) => {
      const rIdx = Number(el.dataset.row);
      const lIdx = Number(el.dataset.lane);
      el.addEventListener("mouseenter", (evt) => {
        const r = rows[rIdx];
        showTooltip(
          evt,
          `<div class="pt-head"><span>Not taken · ${esc(state.lanes[lIdx].name)}</span></div>
           <div class="pt-meta">Available on Turn ${r.seqStart} — click for counterfactual</div>`
        );
      });
      el.addEventListener("mouseleave", hideTooltip);
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        state.selected = { type: "unhit", rowIdx: rIdx, lane: lIdx };
        renderBoard();
        renderInspector();
        syncMobileChrome();
        openMobileSheet();
      });
    });

    document.querySelectorAll('[data-action="locked"]').forEach((el) => {
      const rIdx = Number(el.dataset.row);
      const lIdx = Number(el.dataset.lane);
      el.addEventListener("mouseenter", (evt) => {
        const first = ((task.deniedLanes || {})[String(lIdx)] || [])[0];
        showTooltip(
          evt,
          `<div class="pt-head" style="color:var(--warning)"><span>Policy Locked · ${esc(state.lanes[lIdx].name)}</span></div>
           <div class="pt-meta">${esc(first?.reason || "Blocked by policy")}</div>`
        );
      });
      el.addEventListener("mouseleave", hideTooltip);
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        state.selected = { type: "locked", rowIdx: rIdx, lane: lIdx };
        renderBoard();
        renderInspector();
        syncMobileChrome();
        openMobileSheet();
      });
    });

    document.querySelectorAll('[data-action="lane"]').forEach((el) => {
      el.addEventListener("click", () => {
        const lane = Number(el.dataset.lane);
        if ((task.deniedLanes || {})[String(lane)]) {
          state.selected = { type: "locked", rowIdx: 0, lane };
          renderBoard();
          renderInspector();
          syncMobileChrome();
          openMobileSheet();
        }
      });
    });

    document.querySelectorAll('[data-action="row"]').forEach((el) => {
      el.addEventListener("click", () => {
        const rowIdx = Number(el.dataset.row);
        const r = rows[rowIdx];
        state.selected = { type: "peg", rowIdx, lane: r?.lanesHit[0] ?? -1 };
        renderBoard();
        renderInspector();
        syncMobileChrome();
        openMobileSheet();
      });
    });
    syncMobileChrome();
  }

  // --- Compare 2x Board ---
  function renderCompareBoard() {
    hideTooltip();
    if (!state.comparePair) return;
    const { a, b } = state.comparePair;
    const rowsA = buildRows(a, state.foldLoops);
    const rowsB = buildRows(b, state.foldLoops);
    const maxRows = Math.max(1, rowsA.length, rowsB.length);
    const colW = PLAY_W / state.lanes.length;

    document.getElementById("btnPlay").disabled = true;
    document.getElementById("btnPrev").disabled = true;
    document.getElementById("btnNext").disabled = true;
    document.getElementById("btnAll").disabled = true;
    document.getElementById("btnFold").disabled = false;
    document.getElementById("btnFold").classList.toggle("toggled", state.foldLoops);
    document.getElementById("stepLabel").textContent = "Overlay";

    const HEADER_H = 68;
    const HOPPER_H = 34;
    const ROW_H = maxRows > 18 ? 34 : 42;
    const BOARD_TOP = HEADER_H + HOPPER_H;
    const BOARD_H = maxRows * ROW_H + 18;
    const SLOT_TOP = BOARD_TOP + BOARD_H;
    const SLOT_H = 58;
    const TOTAL_H = SLOT_TOP + SLOT_H + 10;
    const rowY = (idx) => BOARD_TOP + 18 + idx * ROW_H;
    const midX = LEFT_M + PLAY_W / 2;

    let svg = `<svg class="plinko" viewBox="0 0 ${W} ${TOTAL_H}" xmlns="http://www.w3.org/2000/svg">`;
    svg += `<defs><pattern id="lockHatchC" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="8" stroke="var(--warning)" stroke-opacity="0.16" stroke-width="2" /></pattern></defs>`;
    svg += `<rect x="${LEFT_M}" y="${BOARD_TOP - 4}" width="${PLAY_W}" height="${BOARD_H + 4}" rx="10" fill="var(--board-bg)" stroke="var(--border-strong)" stroke-width="1" />`;

    for (let c = 0; c < state.lanes.length; c++) {
      const x0 = LEFT_M + c * colW;
      const cx = laneX(c);
      const isLocked = Boolean((a.deniedLanes || {})[String(c)] || (b.deniedLanes || {})[String(c)]);
      if (isLocked) svg += `<rect x="${x0 + 3}" y="${BOARD_TOP}" width="${colW - 6}" height="${BOARD_H - 2}" rx="5" fill="url(#lockHatchC)" stroke="var(--warning)" stroke-opacity="0.28" stroke-dasharray="3 3" />`;
      if (c > 0) svg += `<line x1="${x0}" y1="${BOARD_TOP + 2}" x2="${x0}" y2="${SLOT_TOP}" stroke="var(--border)" stroke-width="0.75" />`;
      const headFill = isLocked ? "var(--warning)" : "var(--muted)";
      svg += `<g transform="translate(${cx - 7}, 9) scale(0.875)" fill="none" stroke="${headFill}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${LANE_ICON_PATHS[c] || ""}</g>`;
      svg += `<text x="${cx}" y="35" text-anchor="middle" font-size="9.2" font-weight="600" fill="${headFill}">${esc(state.lanes[c].short[0])}</text>`;
      svg += `<text x="${cx}" y="46" text-anchor="middle" font-size="9.2" font-weight="600" fill="${headFill}">${esc(state.lanes[c].short[1])}</text>`;
      if (isLocked) svg += `<text x="${cx}" y="58" text-anchor="middle" font-family="var(--font-mono)" font-size="7.6" font-weight="700" fill="var(--warning)">LOCKED</text>`;
    }

    for (let i = 0; i < maxRows; i++) {
      const y = rowY(i);
      svg += `<text x="${LEFT_M - 9}" y="${y + 3}" text-anchor="end" font-family="var(--font-mono)" font-size="9.5" fill="var(--muted)">R${i + 1}</text>`;
      for (let c = 0; c < state.lanes.length; c++) {
        svg += `<circle cx="${laneX(c)}" cy="${y}" r="2.5" fill="var(--muted)" fill-opacity="0.26" />`;
      }
    }

    function drawOverlay(rows, task, color, xOff, tag) {
      let prev = [{ x: midX + xOff, y: HEADER_H + 14 }];
      for (let i = 0; i < rows.length; i++) {
        const r = rows[i];
        const y = rowY(i);
        if (r.isFinal && r.role !== "lead") continue;
        const targets = r.isFinal
          ? [{ x: slotX(task.outcomeSlot) + xOff, y: SLOT_TOP + 17 }]
          : r.lanesHit.map((l) => ({ x: laneX(l) + xOff, y, lane: l, calls: r.byLane.get(l) }));
        const sCenter = { x: prev.reduce((s, p) => s + p.x, 0) / prev.length, y: prev[0].y };
        for (const t of targets) {
          svg += `<path d="${bezierArc(sCenter.x, sCenter.y, t.x, t.y)}" fill="none" stroke="${color}" stroke-width="2.2" stroke-opacity="0.82" stroke-linecap="round" />`;
        }
        for (const t of targets) {
          if (t.lane === undefined) continue;
          const errs = t.calls.filter((c) => c.isError).length;
          svg += `<g class="peg-hit" data-action="cmp" data-tag="${tag}" data-row="${i}" data-lane="${t.lane}">`;
          if (errs > 0) svg += `<circle cx="${t.x}" cy="${t.y}" r="9.8" fill="none" stroke="var(--destructive)" stroke-width="2" />`;
          svg += `<circle class="peg-core" cx="${t.x}" cy="${t.y}" r="7" fill="${color}" stroke="var(--board-bg)" stroke-width="1.6" />`;
          svg += `<text x="${t.x}" y="${t.y + 2.8}" text-anchor="middle" font-family="var(--font-mono)" font-size="7.5" font-weight="700" fill="#ffffff">${t.calls.length > 1 ? t.calls.length : tag}</text>`;
          svg += `</g>`;
        }
        if (!r.isFinal) prev = targets;
      }
      const hasLeadFinal = rows.some((r) => r.role === "lead" && r.isFinal);
      if (!hasLeadFinal && prev.length) {
        svg += `<path d="${bezierArc(prev[0].x, prev[0].y, slotX(task.outcomeSlot) + xOff, SLOT_TOP + 17)}" fill="none" stroke="${color}" stroke-width="2" stroke-dasharray="4 3" stroke-opacity="0.75" />`;
      }
    }

    drawOverlay(rowsA, a, "var(--chart-1)", -7.5, "A");
    drawOverlay(rowsB, b, "var(--chart-4)", +7.5, "B");

    svg += `<circle cx="${midX - 10}" cy="${HEADER_H + 14}" r="7.5" fill="var(--chart-1)" stroke="var(--surface)" stroke-width="1.8" />`;
    svg += `<text x="${midX - 10}" y="${HEADER_H + 17}" text-anchor="middle" font-family="var(--font-mono)" font-size="8" font-weight="700" fill="#ffffff">A</text>`;
    svg += `<circle cx="${midX + 10}" cy="${HEADER_H + 14}" r="7.5" fill="var(--chart-4)" stroke="var(--surface)" stroke-width="1.8" />`;
    svg += `<text x="${midX + 10}" y="${HEADER_H + 17}" text-anchor="middle" font-family="var(--font-mono)" font-size="8" font-weight="700" fill="#ffffff">B</text>`;

    const sw = PLAY_W / state.slots.length;
    for (let s = 0; s < state.slots.length; s++) {
      const sl = state.slots[s];
      const sc = SLOT_COLORS[sl.id] || "var(--primary)";
      const x0 = LEFT_M + s * sw;
      const cx = x0 + sw / 2;
      const hitA = a.outcomeSlot === sl.id;
      const hitB = b.outcomeSlot === sl.id;
      const hit = hitA || hitB;
      svg += `<line x1="${x0}" y1="${SLOT_TOP - 3}" x2="${x0}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" />`;
      if (s === state.slots.length - 1) svg += `<line x1="${x0 + sw}" y1="${SLOT_TOP - 3}" x2="${x0 + sw}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" />`;
      svg += `<rect x="${x0 + 4}" y="${SLOT_TOP + 3}" width="${sw - 8}" height="${SLOT_H - 6}" rx="8" fill="${hit ? `color-mix(in srgb, ${sc} 16%, var(--board-bg))` : "var(--bg-subtle)"}" stroke="${hit ? sc : "var(--border)"}" stroke-width="${hit ? 1.8 : 0.9}" />`;
      if (hitA && hitB) {
        svg += `<circle cx="${cx - 8}" cy="${SLOT_TOP + 17}" r="6" fill="var(--chart-1)" stroke="var(--surface)" stroke-width="1.5" />`;
        svg += `<circle cx="${cx + 8}" cy="${SLOT_TOP + 17}" r="6" fill="var(--chart-4)" stroke="var(--surface)" stroke-width="1.5" />`;
      } else if (hitA) {
        svg += `<circle cx="${cx}" cy="${SLOT_TOP + 17}" r="6" fill="var(--chart-1)" stroke="var(--surface)" stroke-width="1.5" />`;
      } else if (hitB) {
        svg += `<circle cx="${cx}" cy="${SLOT_TOP + 17}" r="6" fill="var(--chart-4)" stroke="var(--surface)" stroke-width="1.5" />`;
      }
      svg += `<text x="${cx}" y="${SLOT_TOP + (hit ? 36 : 29)}" text-anchor="middle" font-size="9.5" font-weight="${hit ? "700" : "600"}" fill="${hit ? "var(--fg)" : "var(--muted)"}">${esc(sl.label)}</text>`;
      svg += `<text x="${cx}" y="${SLOT_TOP + (hit ? 47 : 41)}" text-anchor="middle" font-size="8" fill="var(--muted)">${esc(sl.sub)}</text>`;
    }

    svg += `</svg>`;
    document.getElementById("boardWrap").innerHTML = svg;
    document.querySelectorAll('[data-action="cmp"]').forEach((el) => {
      el.addEventListener("click", () => {
        const tag = el.dataset.tag;
        const t = tag === "A" ? a : b;
        const rows = tag === "A" ? rowsA : rowsB;
        state.selected = { type: "compare_peg", tag, task: t, row: rows[Number(el.dataset.row)], lane: Number(el.dataset.lane) };
        renderInspector();
        syncMobileChrome();
        openMobileSheet();
      });
    });
    syncMobileChrome();
  }

  // --- Galton Density Board ---
  function renderGaltonBoard() {
    hideTooltip();
    const g = state.galtonData;
    if (!g) return;
    const colW = PLAY_W / state.lanes.length;

    document.getElementById("btnPlay").disabled = true;
    document.getElementById("btnPrev").disabled = true;
    document.getElementById("btnNext").disabled = true;
    document.getElementById("btnAll").disabled = true;
    document.getElementById("btnFold").disabled = true;
    document.getElementById("stepLabel").textContent = `${g.taskCount} Runs`;

    const HEADER_H = 72;
    const HOPPER_H = 30;
    const ROW_H = 58;
    const BOARD_TOP = HEADER_H + HOPPER_H;
    const BOARD_H = g.bands.length * ROW_H + 22;
    const SLOT_TOP = BOARD_TOP + BOARD_H;
    const SLOT_H = 60;
    const TOTAL_H = SLOT_TOP + SLOT_H + 10;
    const bandY = (b) => BOARD_TOP + 26 + b * ROW_H;
    const maxCalls = Math.max(1, ...g.cells.flat().map((c) => c.calls));
    const midX = LEFT_M + PLAY_W / 2;

    let svg = `<svg class="plinko" viewBox="0 0 ${W} ${TOTAL_H}" xmlns="http://www.w3.org/2000/svg">`;
    svg += `<rect x="${LEFT_M}" y="${BOARD_TOP - 4}" width="${PLAY_W}" height="${BOARD_H + 4}" rx="10" fill="var(--board-bg)" stroke="var(--border-strong)" stroke-width="1" />`;

    for (let c = 0; c < state.lanes.length; c++) {
      const x0 = LEFT_M + c * colW;
      const cx = laneX(c);
      const laneTotal = g.cells.reduce((s, row) => s + row[c].calls, 0);
      if (c > 0) svg += `<line x1="${x0}" y1="${BOARD_TOP + 2}" x2="${x0}" y2="${SLOT_TOP}" stroke="var(--border)" stroke-width="0.75" />`;
      const col = laneTotal > 0 ? "var(--fg)" : "var(--muted)";
      svg += `<g transform="translate(${cx - 7}, 9) scale(0.875)" fill="none" stroke="${laneTotal > 0 ? "var(--primary)" : "var(--muted)"}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${LANE_ICON_PATHS[c] || ""}</g>`;
      svg += `<text x="${cx}" y="35" text-anchor="middle" font-size="9.2" font-weight="600" fill="${col}">${esc(state.lanes[c].short[0])}</text>`;
      svg += `<text x="${cx}" y="46" text-anchor="middle" font-size="9.2" font-weight="600" fill="${col}">${esc(state.lanes[c].short[1])}</text>`;
      svg += `<text x="${cx}" y="58" text-anchor="middle" font-family="var(--font-mono)" font-size="8" font-weight="600" fill="${laneTotal ? "var(--primary)" : "var(--muted)"}">${laneTotal} hits</text>`;
    }

    svg += `<text x="${midX}" y="${HEADER_H + 16}" text-anchor="middle" font-size="10" font-weight="600" fill="var(--muted)">${g.taskCount} Runs Dropped · Normalized Depth Phases</text>`;

    for (let b = 0; b < g.bands.length; b++) {
      const y = bandY(b);
      svg += `<text x="${LEFT_M - 9}" y="${y + 3}" text-anchor="end" font-family="var(--font-mono)" font-size="9.5" fill="var(--muted)">P${b + 1}</text>`;
      const rowSum = g.cells[b].reduce((s, c) => s + c.calls, 0);
      svg += `<text x="${LEFT_M + PLAY_W + 9}" y="${y + 3}" font-family="var(--font-mono)" font-size="8.5" fill="var(--muted)">${rowSum} calls</text>`;
    }

    for (const [k, cnt] of Object.entries(g.transitions || {})) {
      const [p1, p2] = k.split("->");
      const [b1, l1] = p1.split(",").map(Number);
      const [b2, l2] = p2.split(",").map(Number);
      const sw = Math.min(11, 1.3 + cnt * 1.1);
      svg += `<path d="${bezierArc(laneX(l1), bandY(b1), laneX(l2), bandY(b2))}" fill="none" stroke="var(--chart-1)" stroke-width="${sw}" stroke-opacity="${Math.min(0.45, 0.1 + cnt * 0.06)}" stroke-linecap="round" />`;
    }

    for (let b = 0; b < g.bands.length; b++) {
      const y = bandY(b);
      for (let c = 0; c < state.lanes.length; c++) {
        const cell = g.cells[b][c];
        const cx = laneX(c);
        if (cell.calls === 0) {
          svg += `<circle cx="${cx}" cy="${y}" r="2.6" fill="var(--muted)" fill-opacity="0.25" />`;
        } else {
          const r = 7.5 + (cell.calls / maxCalls) * 11.5;
          svg += `<g class="peg-hit" data-action="galton" data-band="${b}" data-lane="${c}">`;
          if (cell.errors > 0) svg += `<circle cx="${cx}" cy="${y}" r="${r + 2.8}" fill="none" stroke="var(--destructive)" stroke-width="2" />`;
          svg += `<circle class="peg-core" cx="${cx}" cy="${y}" r="${r.toFixed(1)}" fill="var(--chart-1)" fill-opacity="${(0.5 + 0.46 * (cell.calls / maxCalls)).toFixed(2)}" stroke="var(--board-bg)" stroke-width="1.8" />`;
          svg += `<text x="${cx}" y="${y + 3.2}" text-anchor="middle" font-family="var(--font-mono)" font-size="9" font-weight="700" fill="#ffffff">${cell.calls}</text>`;
          svg += `</g>`;
        }
      }
    }

    const sw = PLAY_W / state.slots.length;
    for (let s = 0; s < state.slots.length; s++) {
      const sl = state.slots[s];
      const sc = SLOT_COLORS[sl.id] || "var(--primary)";
      const x0 = LEFT_M + s * sw;
      const cx = x0 + sw / 2;
      const pucks = (g.slots || {})[sl.id] || [];
      const hit = pucks.length > 0;
      svg += `<line x1="${x0}" y1="${SLOT_TOP - 3}" x2="${x0}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" />`;
      if (s === state.slots.length - 1) svg += `<line x1="${x0 + sw}" y1="${SLOT_TOP - 3}" x2="${x0 + sw}" y2="${SLOT_TOP + SLOT_H}" stroke="var(--border-strong)" stroke-width="2" />`;
      svg += `<rect x="${x0 + 4}" y="${SLOT_TOP + 3}" width="${sw - 8}" height="${SLOT_H - 6}" rx="8" fill="${hit ? `color-mix(in srgb, ${sc} 15%, var(--board-bg))` : "var(--bg-subtle)"}" stroke="${hit ? sc : "var(--border)"}" stroke-width="${hit ? 1.6 : 0.9}" />`;
      const showPucks = pucks.slice(0, 6);
      showPucks.forEach((_, idx) => {
        const px = cx + (idx - (showPucks.length - 1) / 2) * 11;
        svg += `<circle cx="${px}" cy="${SLOT_TOP + 18}" r="4.8" fill="${sc}" stroke="var(--surface)" stroke-width="1.3" />`;
      });
      svg += `<text x="${cx}" y="${SLOT_TOP + 38}" text-anchor="middle" font-size="9.5" font-weight="${hit ? "700" : "600"}" fill="${hit ? "var(--fg)" : "var(--muted)"}">${esc(sl.label)}</text>`;
      svg += `<text x="${cx}" y="${SLOT_TOP + 50}" text-anchor="middle" font-family="var(--font-mono)" font-size="8.5" fill="var(--muted)">${pucks.length}/${g.taskCount} runs</text>`;
    }
    svg += `</svg>`;
    document.getElementById("boardWrap").innerHTML = svg;

    document.querySelectorAll('[data-action="galton"]').forEach((el) => {
      el.addEventListener("click", () => {
        const band = Number(el.dataset.band);
        const lane = Number(el.dataset.lane);
        state.selected = { type: "galton_cell", band, bandName: g.bands[band], lane, cell: g.cells[band][lane] };
        renderInspector();
        syncMobileChrome();
        openMobileSheet();
      });
    });
    syncMobileChrome();
  }

  function renderBoard() {
    if (state.view === "compare") renderCompareBoard();
    else if (state.view === "galton") renderGaltonBoard();
    else if (state.activeTask) renderSingleBoard(state.activeTask);
  }

  // --- Inspector Panel ---
  function renderInspector() {
    const el = document.getElementById("inspectorBody");

    if (state.inspectorTab === "logs") {
      if (!state.activeTask) {
        el.innerHTML = `<div class="empty-state">Select a single run to view its correlated JSON service logs.</div>`;
        return;
      }
      if (state.logs === null) {
        el.innerHTML = `<div class="empty-state">Loading correlated logs…</div>`;
        return;
      }
      const filtered = state.logs.filter((rec) => {
        if (state.logLevelFilter === "error") {
          return ["ERROR", "CRITICAL", "WARN", "WARNING"].includes(String(rec.level || "").toUpperCase());
        }
        return true;
      });
      el.innerHTML = `
        <div class="log-controls">
          <button class="pill ${state.logLevelFilter === "all" ? "active" : ""}" data-ll="all">All (${state.logs.length})</button>
          <button class="pill ${state.logLevelFilter === "error" ? "active" : ""}" data-ll="error">Errors / Warn</button>
        </div>
        ${
          !filtered.length
            ? `<div class="empty-state">No log lines match for <code>${esc(state.activeTask.taskId)}</code>.</div>`
            : filtered
                .slice(-120)
                .reverse()
                .map((rec) => {
                  const isErr = ["ERROR", "CRITICAL"].includes(String(rec.level || "").toUpperCase());
                  const ts = String(rec.ts || "").slice(11, 23);
                  return `
                    <div class="log-row ${isErr ? "err" : ""}">
                      <div class="log-head">
                        <span>${esc(ts)} · <strong>${esc(rec.service || "svc")}</strong></span>
                        <span>${esc(rec.level || "INFO")}</span>
                      </div>
                      <div class="log-msg">${esc(rec.event ? `[${rec.event}] ` : "")}${esc(rec.msg || JSON.stringify(rec).slice(0, 140))}</div>
                    </div>`;
                })
                .join("")
        }
      `;
      el.querySelectorAll("[data-ll]").forEach((b) => {
        b.addEventListener("click", () => {
          state.logLevelFilter = b.dataset.ll;
          renderInspector();
        });
      });
      return;
    }

    if (state.view === "compare") {
      if (state.selected?.type === "compare_peg") {
        const { tag, task, row, lane } = state.selected;
        const calls = row.byLane.get(lane) || [];
        el.innerHTML = `
          <div class="inspector-head">
            <div class="inspector-title">
              <span class="badge" style="color:${tag === "A" ? "var(--chart-1)" : "var(--chart-4)"}">Run ${tag} · ${esc(task.taskId.slice(0, 12))}</span>
              <span>Turn ${row.seqStart} · ${esc(state.lanes[lane].name)}</span>
            </div>
            <span class="inspector-meta">${fmtTokens(row.tokens)} tok · ${fmtCost(row.cost)}</span>
          </div>
          <div class="call-list">
            ${calls
              .map(
                (c) => `
              <div class="call-item ${c.isError ? "err" : ""}">
                <div class="call-top">
                  <span class="call-name">${esc(c.name)}</span>
                  <span class="badge ${c.isError ? "err" : "ok"}">${c.isError ? "ERROR" : "OK"}</span>
                </div>
                <div class="call-args">${esc(c.args || "(no args)")}</div>
                ${c.resultPreview ? `<div class="call-res">${esc(c.resultPreview)}</div>` : ""}
              </div>`
              )
              .join("")}
          </div>
        `;
        return;
      }
      el.innerHTML = `<div class="empty-state">Click any <strong>A</strong> or <strong>B</strong> peg on the board to compare exact tool calls, arguments, and errors.</div>`;
      return;
    }

    if (state.view === "galton") {
      if (state.selected?.type === "galton_cell") {
        const { bandName, lane, cell } = state.selected;
        const tools = Object.entries(cell.tools || {}).sort((a, b) => b[1] - a[1]);
        el.innerHTML = `
          <div class="inspector-head">
            <div class="inspector-title">
              <span>${esc(bandName)} · ${esc(state.lanes[lane].name)}</span>
              <span class="badge">${cell.calls} calls · ${cell.tasks.length} runs</span>
              ${cell.errors ? `<span class="badge err">${cell.errors} errors</span>` : ""}
            </div>
          </div>
          <div class="call-list">
            ${tools
              .map(
                ([name, cnt]) => `
              <div class="call-item">
                <div class="call-top"><span class="call-name">${esc(name)}</span><span class="badge">${cnt}×</span></div>
              </div>`
              )
              .join("")}
          </div>
        `;
        return;
      }
      el.innerHTML = `<div class="empty-state">Click any heat-scaled peg to see which tools drove traffic during that phase.</div>`;
      return;
    }

    const task = state.activeTask;
    if (!task) {
      el.innerHTML = `<div class="empty-state">Select a run to inspect its trajectory.</div>`;
      return;
    }
    const rows = buildRows(task, state.foldLoops);
    if (!rows.length) {
      el.innerHTML = `
        <div class="inspector-head">
          <div class="inspector-title"><span>${esc(task.taskId)}</span><span class="badge">${esc(task.status)}</span></div>
          <span class="inspector-meta">${esc(task.spaceName)} (${esc(task.spaceId || "")})</span>
        </div>
        <div class="empty-state" style="padding:12px 0">No Pi Durable turns recorded for this task.</div>
      `;
      return;
    }
    const sel = state.selected || defaultSelection(rows);

    if (sel.type === "locked") {
      const denies = (task.deniedLanes || {})[String(sel.lane)] || [];
      el.innerHTML = `
        <div class="inspector-head">
          <div class="inspector-title">
            <span class="badge warn">${SVG_ICONS.lock}Policy-Locked Lane</span>
            <span>${esc(state.lanes[sel.lane].full)}</span>
          </div>
          <span class="inspector-meta">Broker token_mint_log</span>
        </div>
        <div class="call-list">
          ${denies
            .map(
              (d) => `
            <div class="call-item err">
              <div class="call-top"><span class="call-name">${esc(d.tool)}</span><span class="badge warn">DENIED</span></div>
              <div class="call-res">${esc(d.reason)}</div>
            </div>`
            )
            .join("")}
        </div>
      `;
      return;
    }

    const row = rows[sel.rowIdx] || rows[0];
    if (sel.type === "unhit") {
      const chosen =
        row.lanesHit.map((l) => state.lanes[l].name).join(", ") ||
        (row.role === "lead" ? "Final Response" : "Subagent Return");
      el.innerHTML = `
        <div class="inspector-head">
          <div class="inspector-title">
            <span class="badge">Path Not Taken</span>
            <span>Turn ${row.seqStart} · ${esc(state.lanes[sel.lane].name)}</span>
          </div>
          <span class="inspector-meta">Role: ${esc(row.role)}</span>
        </div>
        <p style="margin:0 0 12px;color:var(--fg-2);font-size:12px;line-height:1.5">
          On <strong>Turn ${row.seqStart}</strong>, <strong>${esc(state.lanes[sel.lane].full)}</strong> was available on the board but not invoked.
          Instead, <strong style="color:${ROLE_COLORS[row.role]}">${esc(row.role)}</strong> bounced to <strong>${esc(chosen)}</strong>.
        </p>
        ${row.turns[0]?.thinking ? `<div class="thinking-box"><div class="thinking-label">Model Reasoning</div>"${esc(row.turns[0].thinking)}"</div>` : ""}
      `;
      return;
    }

    const lane = sel.lane;
    const calls = lane >= 0 && row.byLane.has(lane) ? row.byLane.get(lane) : row.turns.flatMap((t) => t.calls);
    const notTaken = state.lanes.filter((l) => !row.lanesHit.includes(l.id));
    const turnLabel = row.foldCount > 1 ? `Turns ${row.seqStart}–${row.seqEnd}` : `Turn ${row.seqStart}`;
    const laneTitle = lane >= 0 ? state.lanes[lane].name : row.role === "lead" ? "Final Response" : "Subagent Report";
    const firstTurn = row.turns[0];

    // Token breakdown percentages
    const tSum = Math.max(1, (row.inTokens || 0) + (row.cacheRead || 0) + (row.outTokens || 0));
    const pIn = Math.round(((row.inTokens || 0) / tSum) * 100);
    const pCache = Math.round(((row.cacheRead || 0) / tSum) * 100);
    const pOut = Math.max(0, 100 - pIn - pCache);

    el.innerHTML = `
      <div class="inspector-head">
        <div class="inspector-top-row">
          <div class="inspector-title">
            <span class="badge" style="color:${ROLE_COLORS[row.role]};border-color:color-mix(in srgb,${ROLE_COLORS[row.role]} 42%,transparent)">${esc(row.role)}</span>
            <span>${turnLabel} · ${esc(laneTitle)}</span>
            ${calls.some((c) => c.isError) ? `<span class="badge err">${calls.filter((c) => c.isError).length} err</span>` : ""}
          </div>
          <div class="stepper" style="height:24px">
            <button class="step-btn" id="inspPrev" ${row.rowIdx <= 0 ? "disabled" : ""} title="Previous turn">‹</button>
            <button class="step-btn" id="inspNext" ${row.rowIdx >= rows.length - 1 ? "disabled" : ""} title="Next turn">›</button>
          </div>
        </div>
        <span class="inspector-meta">${fmtTokens(row.tokens)} tok · ${fmtCost(row.cost)} · ${esc(firstTurn?.model || "")}</span>
      </div>

      ${
        row.inTokens || row.cacheRead || row.outTokens
          ? `<div class="tok-bar-wrap">
              <div class="tok-bar">
                <div class="tok-seg-in" style="width:${pIn}%"></div>
                <div class="tok-seg-cache" style="width:${pCache}%"></div>
                <div class="tok-seg-out" style="width:${pOut}%"></div>
              </div>
              <div class="tok-legend">
                <span>In ${fmtTokens(row.inTokens)}</span>
                <span>Cache ${fmtTokens(row.cacheRead)} (${pCache}%)</span>
                <span>Out ${fmtTokens(row.outTokens)}</span>
              </div>
            </div>`
          : ""
      }

      ${firstTurn?.thinking ? `<div class="thinking-box"><div class="thinking-label">Model Reasoning</div>"${esc(firstTurn.thinking)}"</div>` : ""}

      ${
        calls.length > 0
          ? `<div class="call-list">
              ${calls
                .slice(0, 14)
                .map(
                  (c) => `
                <div class="call-item ${c.isError ? "err" : ""}">
                  <div class="call-top">
                    <span class="call-name">${esc(c.name)}</span>
                    <span class="badge ${c.isError ? "err" : "ok"}">${c.isError ? "ERROR" : "OK"}</span>
                  </div>
                  <div class="call-args">${esc(c.args || "(no args)")}</div>
                  ${c.resultPreview ? `<div class="call-res">${esc(c.resultPreview)}</div>` : ""}
                </div>`
                )
                .join("")}
              ${calls.length > 14 ? `<div style="font-size:11px;color:var(--muted)">+ ${calls.length - 14} more calls in this folded loop</div>` : ""}
            </div>`
          : `<div class="call-item">
              <div class="call-top">
                <span class="call-name">${row.role === "lead" ? "Assistant Response → Prize Slot" : "Subagent Findings Returned to Lead"}</span>
                <span class="badge ok">${esc(row.role === "lead" ? task.outcomeSlot : "merged")}</span>
              </div>
              <div class="call-res">${esc(firstTurn?.textPreview || task.finalPreview || "(completed)")}</div>
            </div>`
      }

      <div class="counterfactuals">
        <span class="cf-label">Not taken on this turn</span>
        ${notTaken
          .map((l) => {
            const locked = Boolean((task.deniedLanes || {})[String(l.id)]);
            return `<button class="cf-chip ${locked ? "locked" : ""}" data-cf-lane="${l.id}">${locked ? SVG_ICONS.lock : ""}${esc(l.name)}</button>`;
          })
          .join("")}
      </div>
    `;

    document.getElementById("inspPrev")?.addEventListener("click", () => {
      const idx = Math.max(0, row.rowIdx - 1);
      state.selected = { type: "peg", rowIdx: idx, lane: rows[idx]?.lanesHit[0] ?? -1 };
      renderBoard();
      renderInspector();
    });
    document.getElementById("inspNext")?.addEventListener("click", () => {
      const idx = Math.min(rows.length - 1, row.rowIdx + 1);
      state.selected = { type: "peg", rowIdx: idx, lane: rows[idx]?.lanesHit[0] ?? -1 };
      renderBoard();
      renderInspector();
    });
    el.querySelectorAll("[data-cf-lane]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const lId = Number(btn.dataset.cfLane);
        const locked = Boolean((task.deniedLanes || {})[String(lId)]);
        state.selected = { type: locked ? "locked" : "unhit", rowIdx: row.rowIdx, lane: lId };
        renderBoard();
        renderInspector();
      });
    });
  }

  // --- Playback ---
  function stopAnim() {
    state.playing = false;
    if (state.animTimer) {
      clearTimeout(state.animTimer);
      state.animTimer = null;
    }
    state.rippleTarget = null;
  }

  function playDrop() {
    if (state.view !== "single" || !state.activeTask) return;
    if (state.playing) {
      stopAnim();
      renderBoard();
      return;
    }
    const rows = buildRows(state.activeTask, state.foldLoops);
    if (!rows.length) return;
    state.playing = true;
    if (state.visibleStep === null || state.visibleStep >= rows.length) {
      state.visibleStep = 1;
    }

    function tick() {
      if (!state.playing) return;
      const r = rows[state.visibleStep - 1];
      const lane = r?.lanesHit[0] ?? -1;
      state.rippleTarget = { rowIdx: state.visibleStep - 1, lane };
      state.selected = { type: "peg", rowIdx: state.visibleStep - 1, lane };
      renderBoard();
      renderInspector();
      syncMobileChrome();
      centerBoardOnLane(lane);

      if (state.visibleStep >= rows.length) {
        state.playing = false;
        state.animTimer = setTimeout(() => {
          state.rippleTarget = null;
          state.visibleStep = null;
          renderBoard();
          syncMobileChrome();
        }, 650);
        return;
      }
      state.animTimer = setTimeout(() => {
        state.visibleStep += 1;
        tick();
      }, state.playSpeedMs);
    }
    tick();
  }

  function stepTurn(delta) {
    if (state.view !== "single" || !state.activeTask) return;
    stopAnim();
    const rows = buildRows(state.activeTask, state.foldLoops);
    if (!rows.length) return;
    const cur = state.visibleStep === null ? (delta < 0 ? rows.length : 0) : state.visibleStep;
    state.visibleStep = Math.max(1, Math.min(rows.length, cur + delta));
    const r = rows[state.visibleStep - 1];
    state.selected = { type: "peg", rowIdx: state.visibleStep - 1, lane: r?.lanesHit[0] ?? -1 };
    renderBoard();
    renderInspector();
    syncMobileChrome();
    centerBoardOnLane(r?.lanesHit[0] ?? -1);
  }

  // --- Event Wiring & Keyboard Shortcuts ---
  function bindEvents() {
    document.getElementById("btnTheme").addEventListener("click", toggleTheme);
    document.getElementById("brandHome").addEventListener("click", () => {
      state.sidebarNav = "runs";
      updateSidebarNavUI();
      void clearSpaceScope();
    });

    // Jump bar + autocomplete
    const jumpInput = document.getElementById("jumpInput");
    document.getElementById("jumpForm").addEventListener("submit", (e) => {
      e.preventDefault();
      if (jumpInput.value.trim()) void jumpTo(jumpInput.value.trim());
    });
    jumpInput.addEventListener("focus", () => renderJumpDropdown(jumpInput.value));
    jumpInput.addEventListener("input", () => renderJumpDropdown(jumpInput.value));
    jumpInput.addEventListener("blur", () => setTimeout(hideJumpDropdown, 140));

    // Sidebar Runs | Spaces nav
    document.querySelectorAll("#sidebarNav .nav-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        state.sidebarNav = tab.dataset.nav;
        updateSidebarNavUI();
        if (state.sidebarNav === "spaces") void loadSpaces();
        renderSidebarList();
      });
    });

    let searchTimer = null;
    document.getElementById("searchInput").addEventListener("input", (e) => {
      state.searchQuery = e.target.value.trim();
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        if (state.sidebarNav === "spaces") void loadSpaces();
        else void loadTasks(false);
      }, 170);
    });

    document.querySelectorAll("#statusPills .pill").forEach((p) => {
      p.addEventListener("click", () => {
        state.statusFilter = p.dataset.status;
        document.querySelectorAll("#statusPills .pill").forEach((x) => x.classList.toggle("active", x === p));
        void loadTasks(false);
      });
    });

    document.querySelectorAll("#modeSwitch .seg, #mobileModeSwitch .seg").forEach((btn) => {
      btn.addEventListener("click", () => {
        const v = btn.dataset.view;
        if (v === "single") {
          const tid = state.activeTaskId || state.tasks[0]?.taskId;
          if (tid) void openTask(tid);
        } else if (v === "compare") {
          const picked = Array.from(state.checkedIds);
          const withHarness = state.tasks.filter((t) => t.hasHarness);
          if (picked.length >= 2) void openCompare(picked[0], picked[1]);
          else if (withHarness.length >= 2) void openCompare(withHarness[0].taskId, withHarness[1].taskId);
        } else if (v === "galton") {
          const picked = Array.from(state.checkedIds);
          void openGalton(picked.length >= 2 ? picked : null);
        }
      });
    });

    document.getElementById("btnSelCompare").addEventListener("click", () => {
      const picked = Array.from(state.checkedIds);
      if (picked.length === 2) void openCompare(picked[0], picked[1]);
    });
    document.getElementById("btnSelGalton").addEventListener("click", () => {
      const picked = Array.from(state.checkedIds);
      if (picked.length >= 2) void openGalton(picked);
    });
    document.getElementById("btnSelClear").addEventListener("click", () => {
      state.checkedIds.clear();
      renderSidebarList();
    });

    document.querySelectorAll(".itabs-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.inspectorTab = btn.dataset.itab;
        document.querySelectorAll(".itabs-btn").forEach((x) => x.classList.toggle("active", x === btn));
        if (state.inspectorTab === "logs") void loadLogsForActive();
        else renderInspector();
      });
    });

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

    // Mobile drawer, search overlay, zoom toggle, bottom sheet & thumb dock
    document.getElementById("btnMobileMenu")?.addEventListener("click", openMobileDrawer);
    document.getElementById("btnMobileContext")?.addEventListener("click", openMobileDrawer);
    document.getElementById("btnCloseDrawer")?.addEventListener("click", closeMobileOverlays);
    document.getElementById("btnCloseSheet")?.addEventListener("click", closeMobileOverlays);
    document.getElementById("sheetHandle")?.addEventListener("click", closeMobileOverlays);
    document.getElementById("mobileBackdrop")?.addEventListener("click", closeMobileOverlays);
    document.getElementById("btnMobileSearch")?.addEventListener("click", openMobileSearch);

    document.getElementById("btnBoardZoom")?.addEventListener("click", () => {
      state.mobileFitMode = !state.mobileFitMode;
      const wrap = document.getElementById("boardWrap");
      wrap?.classList.toggle("fit-mode", state.mobileFitMode);
      const btn = document.getElementById("btnBoardZoom");
      if (btn) {
        btn.textContent = state.mobileFitMode ? "Zoom 1:1" : "Fit";
        btn.classList.toggle("toggled", state.mobileFitMode);
      }
    });

    document.getElementById("dockPlay")?.addEventListener("click", playDrop);
    document.getElementById("dockPrev")?.addEventListener("click", () => stepTurn(-1));
    document.getElementById("dockNext")?.addEventListener("click", () => stepTurn(1));
    document.getElementById("dockInspect")?.addEventListener("click", openMobileSheet);

    document.getElementById("btnRefresh").addEventListener("click", () => {
      void loadSpaces();
      void loadTasks(false);
      if (state.view === "single" && state.activeTaskId) void openTask(state.activeTaskId);
      else if (state.view === "galton") void openGalton(state.checkedIds.size >= 2 ? Array.from(state.checkedIds) : null);
    });

    document.getElementById("btnAutoRefresh").addEventListener("click", () => {
      state.autoRefresh = !state.autoRefresh;
      const btn = document.getElementById("btnAutoRefresh");
      btn.classList.toggle("live-on", state.autoRefresh);
      document.getElementById("liveLabel").textContent = state.autoRefresh ? "Live" : "Live";
      clearInterval(state.refreshTimer);
      if (state.autoRefresh) {
        state.refreshTimer = setInterval(() => {
          void loadTasks(false);
          if (state.view === "single" && state.activeTaskId && !state.playing) {
            apiGet(`/api/tasks/${encodeURIComponent(state.activeTaskId)}/plinko`)
              .then((d) => {
                state.activeTask = d.task;
                renderSummary();
                renderBoard();
              })
              .catch(() => {});
          }
        }, 4000);
      }
    });

    // Keyboard shortcuts
    document.addEventListener("keydown", (e) => {
      const tag = (e.target?.tagName || "").toLowerCase();
      const inInput = tag === "input" || tag === "textarea";
      if ((e.key === "/" || ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k")) && !inInput) {
        e.preventDefault();
        jumpInput.focus();
        jumpInput.select();
        return;
      }
      if (e.key === "Escape") {
        hideJumpDropdown();
        if (inInput) e.target.blur();
        return;
      }
      if (inInput) return;
      if (e.key === " ") {
        e.preventDefault();
        playDrop();
      } else if (e.key === "ArrowUp" || e.key === "k") {
        e.preventDefault();
        stepTurn(-1);
      } else if (e.key === "ArrowDown" || e.key === "j") {
        e.preventDefault();
        stepTurn(1);
      } else if (e.key.toLowerCase() === "f") {
        document.getElementById("btnFold").click();
      } else if (e.key.toLowerCase() === "r") {
        document.getElementById("btnRefresh").click();
      }
    });
  }

  // --- Bootstrap ---
  async function init() {
    initTheme();
    bindEvents();
    void loadSpaces();

    const params = new URLSearchParams(window.location.search);
    const paramSpace = params.get("space");
    const paramTask = params.get("task");
    const paramView = params.get("view");
    const paramA = params.get("a");
    const paramB = params.get("b");

    if (paramSpace) {
      if (paramView === "galton") {
        await openSpace(paramSpace, { openView: "galton" });
      } else if (paramTask) {
        await openSpace(paramSpace, { keepActiveTask: true });
        await openTask(paramTask);
      } else {
        await openSpace(paramSpace);
      }
      return;
    }

    await loadTasks(!paramTask && !paramView);
    if (paramView === "compare" && paramA && paramB) {
      await openCompare(paramA, paramB);
    } else if (paramView === "galton") {
      await openGalton(null);
    } else if (paramTask) {
      await openTask(paramTask);
    }
  }

  void init();
})();
