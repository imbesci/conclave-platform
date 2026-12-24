// Main SPA router, Omni-Search (Cmd+K), Slide-Over Inspector Drawer, Theme & Auto-Refresh.

import { api, entityLink, esc, fmtRelTime, statusPill } from "./utils.js";
import {
  cleanupLogsStream,
  renderLogs,
  renderOtlpTraceDetail,
  renderOverview,
  renderTaskXRay,
  renderTasks,
  renderTraces,
} from "./views_core.js";
import {
  renderAudit,
  renderAuditExportDetail,
  renderDatabase,
  renderSandboxDetail,
  renderSandboxSessionDetail,
  renderSandboxes,
  renderSecurity,
  renderSpaceDetail,
  renderSpaces,
  renderWorkflowDetail,
  renderWorkflows,
} from "./views_infra.js";

const VIEW_META = {
  overview: ["Overview", "Live 6-plane topology, KPIs, LLM spend & health"],
  logs: ["Live Logs", "Multi-service SSE tailer & historical regex search"],
  tasks: ["Task X-Ray", "Agent delegation trees, Gantt waterfalls & Pi Durable transcripts"],
  traces: ["Traces & OTLP", "Built-in OTLP/HTTP collector & synthesized task waterfalls"],
  sandboxes: ["Sandboxes", "Isolated execution environments, events & Python cell browser"],
  workflows: ["Workflows & Queues", "Temporal workflows, leases, outbox, playbooks & bridges"],
  audit: ["WORM Audit", "Immutable audit_event stream & SHA-256 chain verifier"],
  security: ["Security & IFC", "KMS broker mints, labels, principals, approvals & platform config"],
  spaces: ["Spaces & Data", "Spaces, epoch intersections, artifacts & data stores"],
  database: ["SQL & Database", "Strictly read-only diagnostic console across all 6 databases"],
};

const ctx = {
  view: "overview",
  logState: { mode: "search", q: "", regex: false, hideHealth: true, httpErrors: false, level: "", paused: false, selectedServices: null },
  taskFilters: { status: "", role: "", requester: "", q: "", rootOnly: false, offset: 0 },
  traceFilters: { tab: "synthesized", service: "", q: "", errorsOnly: false },
  auditFilters: { tab: "events", stream: "", op: "", exported: "", q: "", offset: 0 },
  spaceFilters: { kind: "", q: "" },
  secTab: "broker",
  secDecision: "",
  sbxTab: "sessions",
  wfTab: "temporal",
  sqlState: {
    db: "conclave_app",
    sql: "SELECT created_at, task_id, tool, decision, reason\nFROM token_mint_log\nORDER BY created_at DESC\nLIMIT 50",
  },
  navigate,
  goLogs(svc) {
    ctx.logState.selectedServices = new Set([svc]);
    ctx.logState.mode = "live";
    navigate("logs");
  },
  updateBadges({ services, errors, running, pulse }) {
    document.getElementById("nav-svc-badge").textContent = services || "";
    document.getElementById("nav-err-badge").textContent = errors || "";
    document.getElementById("nav-run-badge").textContent = running || "";
    document.getElementById("sidebar-pulse").textContent = pulse || "Live";
  },
};

const contentEl = document.getElementById("content");
const titleEl = document.getElementById("view-title");
const subEl = document.getElementById("view-subtitle");
const updatedEl = document.getElementById("last-updated");

async function renderCurrentView() {
  const [title, sub] = VIEW_META[ctx.view] || ["Observatory", ""];
  titleEl.textContent = title;
  subEl.textContent = sub;
  document.querySelectorAll(".nav-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === ctx.view);
  });
  if (ctx.view !== "logs") cleanupLogsStream();

  try {
    if (ctx.view === "overview") await renderOverview(contentEl, ctx);
    else if (ctx.view === "logs") await renderLogs(contentEl, ctx);
    else if (ctx.view === "tasks") await renderTasks(contentEl, ctx);
    else if (ctx.view === "traces") await renderTraces(contentEl, ctx);
    else if (ctx.view === "sandboxes") await renderSandboxes(contentEl, ctx);
    else if (ctx.view === "workflows") await renderWorkflows(contentEl, ctx);
    else if (ctx.view === "audit") await renderAudit(contentEl, ctx);
    else if (ctx.view === "security") await renderSecurity(contentEl, ctx);
    else if (ctx.view === "spaces") await renderSpaces(contentEl, ctx);
    else if (ctx.view === "database") await renderDatabase(contentEl, ctx);
    updatedEl.textContent = new Date().toLocaleTimeString([], { hour12: false });
  } catch (err) {
    contentEl.innerHTML = `<div class="err-banner"><b>Failed to load ${esc(title)}:</b> ${esc(err.message)}</div>`;
  }
}

function navigate(view) {
  ctx.view = view;
  document.getElementById("sidebar").classList.remove("open");
  history.replaceState(null, "", `#${view}`);
  renderCurrentView();
}

// ============================================================================
// Slide-Over Deep X-Ray Drawer (with navigation history stack!)
// ============================================================================
const drawerEl = document.getElementById("drawer");
const drawerBackdrop = document.getElementById("drawer-backdrop");
const drawerKicker = document.getElementById("drawer-kicker");
const drawerTitle = document.getElementById("drawer-title");
const drawerBody = document.getElementById("drawer-body");
const drawerBackBtn = document.getElementById("drawer-back-btn");
const drawerStack = [];

async function openInspector(kind, id, pushHistory = true) {
  if (pushHistory && drawerStack.length > 0) {
    const top = drawerStack[drawerStack.length - 1];
    if (top.kind !== kind || top.id !== id) drawerStack.push({ kind, id });
  } else if (pushHistory) {
    drawerStack.push({ kind, id });
  }
  drawerBackBtn.style.display = drawerStack.length > 1 ? "inline-flex" : "none";
  drawerBackdrop.classList.remove("hidden");
  drawerEl.classList.remove("hidden");

  const labels = {
    task: "TASK X-RAY INSPECTOR",
    space: "SPACE & EPOCH INSPECTOR",
    sandbox: "SANDBOX & WORKSPACE INSPECTOR",
    sandbox_session: "PYTHON SESSION INSPECTOR",
    workflow: "TEMPORAL WORKFLOW INSPECTOR",
    audit_export: "WORM AUDIT BUNDLE INSPECTOR",
    trace: "OTLP DISTRIBUTED TRACE",
  };
  drawerKicker.textContent = labels[kind] || "INSPECTOR";
  drawerTitle.textContent = id;

  try {
    if (kind === "task") await renderTaskXRay(drawerBody, id);
    else if (kind === "space") await renderSpaceDetail(drawerBody, id);
    else if (kind === "sandbox") await renderSandboxDetail(drawerBody, id);
    else if (kind === "sandbox_session") await renderSandboxSessionDetail(drawerBody, id);
    else if (kind === "workflow") await renderWorkflowDetail(drawerBody, id);
    else if (kind === "audit_export") await renderAuditExportDetail(drawerBody, id);
    else if (kind === "trace") await renderOtlpTraceDetail(drawerBody, id);
  } catch (err) {
    drawerBody.innerHTML = `<div class="err-banner">${esc(err.message)}</div>`;
  }
}

function closeDrawer() {
  drawerStack.length = 0;
  drawerBackdrop.classList.add("hidden");
  drawerEl.classList.add("hidden");
}

drawerBackBtn.onclick = () => {
  if (drawerStack.length > 1) {
    drawerStack.pop();
    const prev = drawerStack[drawerStack.length - 1];
    openInspector(prev.kind, prev.id, false);
  }
};
document.getElementById("drawer-close-btn").onclick = closeDrawer;
drawerBackdrop.onclick = closeDrawer;

// Global delegated click handler for ANY entity-link or clickable row!
document.addEventListener("click", (ev) => {
  const el = ev.target.closest("[data-inspect-kind]");
  if (!el) return;
  const kind = el.dataset.inspectKind;
  const id = el.dataset.inspectId;
  if (kind && id) {
    ev.stopPropagation();
    closeOmni();
    openInspector(kind, id);
  }
});

// ============================================================================
// Global Omni-Search Modal (Cmd+K / Ctrl+K)
// ============================================================================
const omniBackdrop = document.getElementById("omni-backdrop");
const omniInput = document.getElementById("omni-input");
const omniResults = document.getElementById("omni-results");
let omniTimer = null;

function openOmni() {
  omniBackdrop.classList.remove("hidden");
  omniInput.focus();
  omniInput.select();
}
function closeOmni() {
  omniBackdrop.classList.add("hidden");
}

document.getElementById("omni-open-btn").onclick = openOmni;
omniBackdrop.addEventListener("click", (ev) => { if (ev.target === omniBackdrop) closeOmni(); });

omniInput.addEventListener("input", () => {
  clearTimeout(omniTimer);
  const q = omniInput.value.trim();
  if (!q) {
    omniResults.innerHTML = `<div class="omni-empty">Type any ID, user, tool, or error text to search every Conclave plane.</div>`;
    return;
  }
  omniTimer = setTimeout(async () => {
    omniResults.innerHTML = `<div class="loading-state">Searching across tasks, spaces, broker, audit, sandboxes &amp; logs…</div>`;
    try {
      const r = await api(`/api/search?q=${encodeURIComponent(q)}`);
      const secs = [];
      if (r.tasks.length) {
        secs.push(`<div><div class="omni-sec">Tasks (${r.tasks.length})</div>${r.tasks.map((t) => `
          <div class="omni-item" data-inspect-kind="task" data-inspect-id="${esc(t.task_id)}">
            <span><code class="mono">${esc(t.task_id)}</code> · <span class="pill violet">${esc(t.agent_role)}</span> · ${esc(t.requested_by)} · ${esc(t.space_name || t.space_id)}</span>
            <span>${statusPill(t.status)}</span>
          </div>`).join("")}</div>`);
      }
      if (r.spaces.length) {
        secs.push(`<div><div class="omni-sec">Spaces (${r.spaces.length})</div>${r.spaces.map((s) => `
          <div class="omni-item" data-inspect-kind="space" data-inspect-id="${esc(s.space_id)}">
            <span><code class="mono">${esc(s.space_id)}</code> · <b>${esc(s.name)}</b></span>
            <span class="pill">${esc(s.kind)} · ep ${s.current_epoch}</span>
          </div>`).join("")}</div>`);
      }
      if ((r.sandbox_sessions || []).length) {
        secs.push(`<div><div class="omni-sec">Python Sessions (${r.sandbox_sessions.length})</div>${r.sandbox_sessions.map((s) => `
          <div class="omni-item" data-inspect-kind="sandbox_session" data-inspect-id="${esc(s.session_id)}">
            <span><code class="mono">${esc(s.session_id)}</code> · ${esc(s.scope_key)}</span>
            <span>${statusPill(s.state)}</span>
          </div>`).join("")}</div>`);
      }
      if (r.sandboxes.length) {
        secs.push(`<div><div class="omni-sec">Sandboxes (${r.sandboxes.length})</div>${r.sandboxes.map((s) => `
          <div class="omni-item" data-inspect-kind="sandbox" data-inspect-id="${esc(s.sandbox_id)}">
            <span><code class="mono">${esc(s.sandbox_id)}</code> · ${s.root_task_id ? `task ${esc(s.root_task_id)}` : "warm pool"}</span>
            <span>${statusPill(s.status)}</span>
          </div>`).join("")}</div>`);
      }
      if (r.mints.length) {
        secs.push(`<div><div class="omni-sec">Broker Token Mints (${r.mints.length})</div>${r.mints.map((m) => `
          <div class="omni-item" data-inspect-kind="task" data-inspect-id="${esc(m.task_id)}">
            <span><code class="mono">${esc(m.tool)}</code> · task ${esc(m.task_id)} ${m.reason ? `— ${esc(m.reason)}` : ""}</span>
            <span>${statusPill(m.decision)}</span>
          </div>`).join("")}</div>`);
      }
      if (r.approvals.length) {
        secs.push(`<div><div class="omni-sec">Approvals (${r.approvals.length})</div>${r.approvals.map((a) => `
          <div class="omni-item" data-inspect-kind="task" data-inspect-id="${esc(a.task_id)}">
            <span><code class="mono">${esc(a.approval_id)}</code> · ${esc(a.tool)} · approver ${esc(a.approver)}</span>
            <span>${statusPill(a.status)}</span>
          </div>`).join("")}</div>`);
      }
      if (r.audit_events.length) {
        secs.push(`<div><div class="omni-sec">WORM Audit Events (${r.audit_events.length})</div>${r.audit_events.map((a) => `
          <div class="omni-item" data-omni-audit="${esc(a.record_id)}">
            <span><code class="mono">#${a.seq}</code> · <span class="pill">${esc(a.stream)}</span> · ${esc(a.op)} · ${esc(a.record_id)}</span>
            <span style="font-size:11px;color:var(--muted)">${fmtRelTime(a.recorded_at)}</span>
          </div>`).join("")}</div>`);
      }
      if (r.logs.length) {
        secs.push(`<div><div class="omni-sec">Service Logs (${r.logs.length})</div>${r.logs.slice(0, 12).map((l) => `
          <div class="omni-item" data-omni-log="${esc(l.service)}">
            <span class="mono trunc" style="font-size:11px"><span class="pill">${esc(l.service)}</span> ${esc(l.raw.slice(0, 140))}</span>
            <span>${statusPill(l.level)}</span>
          </div>`).join("")}</div>`);
      }
      omniResults.innerHTML = secs.length ? secs.join("") : `<div class="omni-empty">No results for "${esc(q)}" across any Conclave plane.</div>`;

      omniResults.querySelectorAll("[data-omni-log]").forEach((row) => {
        row.onclick = () => {
          closeOmni();
          ctx.logState.selectedServices = new Set([row.dataset.omniLog]);
          ctx.logState.q = q;
          ctx.logState.mode = "search";
          navigate("logs");
        };
      });
      omniResults.querySelectorAll("[data-omni-audit]").forEach((row) => {
        row.onclick = () => {
          closeOmni();
          ctx.auditFilters.tab = "events";
          ctx.auditFilters.q = row.dataset.omniAudit;
          navigate("audit");
        };
      });
    } catch (err) {
      omniResults.innerHTML = `<div class="err-banner">${esc(err.message)}</div>`;
    }
  }, 180);
});

// ============================================================================
// Keyboard shortcuts, Navigation, Theme & Auto-Refresh
// ============================================================================
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => navigate(btn.dataset.view));
});
document.getElementById("refresh-btn").onclick = () => renderCurrentView();
document.getElementById("mobile-menu-btn").onclick = () => {
  document.getElementById("sidebar").classList.toggle("open");
};

const themeToggle = document.getElementById("theme-toggle");
const savedTheme = localStorage.getItem("conclave-obs-theme") || "dark";
document.documentElement.classList.toggle("dark", savedTheme === "dark");
themeToggle.onclick = () => {
  const isDark = document.documentElement.classList.toggle("dark");
  localStorage.setItem("conclave-obs-theme", isDark ? "dark" : "light");
};

let refreshTimer = null;
const refreshSel = document.getElementById("auto-refresh-select");
function resetAutoRefresh() {
  clearInterval(refreshTimer);
  const ms = Number(refreshSel.value);
  if (ms > 0) {
    refreshTimer = setInterval(() => {
      if (ctx.view !== "logs" && ctx.view !== "database" && drawerEl.classList.contains("hidden")) {
        renderCurrentView();
      }
    }, ms);
  }
}
refreshSel.onchange = resetAutoRefresh;
resetAutoRefresh();

document.addEventListener("keydown", (ev) => {
  if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "k") {
    ev.preventDefault();
    if (omniBackdrop.classList.contains("hidden")) openOmni();
    else closeOmni();
  } else if (ev.key === "Escape") {
    if (!omniBackdrop.classList.contains("hidden")) closeOmni();
    else if (!drawerEl.classList.contains("hidden")) closeDrawer();
  }
});

// Boot from URL hash
const initialHash = location.hash.replace(/^#/, "");
ctx.view = VIEW_META[initialHash] ? initialHash : "overview";
renderCurrentView();
