// Core views: Overview, Live Logs (SSE + Search), Tasks Explorer & X-Ray Drawer, Traces & OTLP.

import {
  api,
  bindWaterfallClicks,
  entityLink,
  esc,
  fmtBytes,
  fmtCost,
  fmtMs,
  fmtNum,
  fmtRelTime,
  fmtTime,
  formatLogMessage,
  renderJsonPre,
  renderStackedBarSvg,
  renderWaterfall,
  statusPill,
} from "./utils.js";

// ============================================================================
// 1. OVERVIEW & COMMAND CENTER
// ============================================================================
export async function renderOverview(el, ctx) {
  const data = await api("/api/overview");
  const k = data.kpis;
  const llm = data.llm?.totals || {};
  const errTotal = Object.values(data.log_errors?.by_service || {}).reduce((a, b) => a + (b.errors || 0), 0);

  // Update sidebar live badges
  ctx.updateBadges({
    services: `${k.services_healthy}/${k.services_total}`,
    errors: errTotal > 0 ? `${errTotal}` : "",
    running: k.running_tasks > 0 ? `${k.running_tasks} live` : "",
    pulse: `${k.services_healthy}/${k.services_total} services · ${fmtNum(k.audit_total)} audit`,
  });

  // Group services by plane
  const planes = {};
  for (const s of data.services || []) {
    (planes[s.plane] ||= []).push(s);
  }

  const planeHtml = Object.entries(planes).map(([plane, svcs]) => `
    <div class="plane-group">
      <div class="plane-title">${esc(plane)}</div>
      <div class="svc-grid">
        ${svcs.map((s) => {
          const dot = s.status === "healthy" ? "ok" : (s.status === "degraded" ? "warn" : "err");
          const errs = data.log_errors?.by_service?.[s.name]?.errors || 0;
          return `
            <div class="svc-card">
              <div class="svc-card-top">
                <div class="svc-name"><span class="dot ${dot}"></span>${esc(s.name)}</div>
                <span class="svc-port">${s.port ? `:${s.port}` : "worker"}</span>
              </div>
              <div class="svc-desc" title="${esc(s.description)}">${esc(s.description)}</div>
              <div class="svc-metrics">
                <span>${s.latency_ms != null ? `${s.latency_ms}ms` : "—"}</span>
                <span>CPU ${s.cpu_pct}%</span>
                <span>${s.rss_mb}MB</span>
                ${s.elapsed ? `<span>up ${esc(s.elapsed)}</span>` : ""}
              </div>
              <div class="svc-foot">
                <span>${fmtBytes(s.log_bytes)} log ${errs ? `<span class="pill err" style="font-size:10px;padding:0 5px">${errs} err</span>` : ""}</span>
                <button class="btn sm ghost" data-jump-log="${esc(s.name)}">Logs →</button>
              </div>
            </div>
          `;
        }).join("")}
      </div>
    </div>
  `).join("");

  const maxTool = Math.max(1, ...(data.charts?.top_tools || []).map((t) => (t.allowed || 0) + (t.denied || 0)));
  const toolsBars = (data.charts?.top_tools || []).map((t) => {
    const total = (t.allowed || 0) + (t.denied || 0);
    const okPct = (t.allowed / maxTool) * 100;
    const errPct = (t.denied / maxTool) * 100;
    return `
      <div class="bar-item">
        <div class="bar-name" title="${esc(t.tool)}">${esc(t.tool)}</div>
        <div class="bar-track">
          <div class="bar-fill" style="width:${okPct.toFixed(1)}%"></div>
          <div class="bar-fill err" style="width:${errPct.toFixed(1)}%"></div>
        </div>
        <div class="bar-val">${fmtNum(total)}${t.denied ? ` <span style="color:var(--err-ink)">(${t.denied})</span>` : ""}</div>
      </div>
    `;
  }).join("") || `<div class="empty-state">No broker mint records.</div>`;

  const maxStream = Math.max(1, ...(data.charts?.audit_streams || []).map((x) => x.cnt));
  const streamBars = (data.charts?.audit_streams || []).map((x) => `
    <div class="bar-item">
      <div class="bar-name">${esc(x.stream)}</div>
      <div class="bar-track"><div class="bar-fill" style="width:${((x.cnt / maxStream) * 100).toFixed(1)}%;background:var(--violet)"></div></div>
      <div class="bar-val">${fmtNum(x.cnt)}</div>
    </div>
  `).join("");

  const cfg = data.platform_config || {};

  el.innerHTML = `
    ${k.actions_frozen ? `<div class="err-banner"><b>EMERGENCY KILL SWITCH ACTIVE:</b> <code>actions_frozen = true</code> in platform_config v${cfg.version}. Outbound actions are blocked fail-closed.</div>` : ""}

    <div class="kpi-grid">
      <div class="kpi">
        <div class="kpi-label">Services Healthy</div>
        <div class="kpi-val" style="color:${k.services_healthy === k.services_total ? "var(--ok)" : "var(--warn)"}">${k.services_healthy} / ${k.services_total}</div>
        <div class="kpi-sub"><span>Provider: <code>${esc(cfg.model_provider || "scripted")}</code></span></div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Agent Tasks</div>
        <div class="kpi-val">${fmtNum(k.total_tasks)}</div>
        <div class="kpi-sub">
          <span style="color:var(--ok-ink)">${fmtNum(k.task_by_status?.done || 0)} done</span>
          ${k.running_tasks ? `<span style="color:var(--accent-ink)">${k.running_tasks} live</span>` : ""}
          ${(k.task_by_status?.failed || 0) ? `<span style="color:var(--err-ink)">${k.task_by_status.failed} fail</span>` : ""}
        </div>
      </div>
      <div class="kpi">
        <div class="kpi-label">LLM Spend &amp; Tokens</div>
        <div class="kpi-val">${fmtCost(llm.total_cost)}</div>
        <div class="kpi-sub"><span>${fmtNum(llm.total_tokens)} tok</span><span>· ${llm.cache_hit_pct || 0}% cache</span></div>
      </div>
      <div class="kpi">
        <div class="kpi-label">KMS Broker Mints</div>
        <div class="kpi-val">${fmtNum((k.tokens_allowed || 0) + (k.tokens_denied || 0))}</div>
        <div class="kpi-sub">
          <span style="color:var(--ok-ink)">${fmtNum(k.tokens_allowed)} ok</span>
          <span style="color:${k.tokens_denied ? "var(--err-ink)" : "var(--muted)"}">${fmtNum(k.tokens_denied)} denied</span>
        </div>
      </div>
      <div class="kpi">
        <div class="kpi-label">WORM Audit Trail</div>
        <div class="kpi-val">${fmtNum(k.audit_total)}</div>
        <div class="kpi-sub"><span>Batch #${k.audit_head_seq}</span><span>· ${fmtNum(k.audit_pending)} pending</span></div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Active State</div>
        <div class="kpi-val">${k.approvals_pending} / ${k.active_sandboxes}</div>
        <div class="kpi-sub"><span>pending appr / sandboxes</span>${k.outbox_failed ? `<span style="color:var(--err-ink)">${k.outbox_failed} outbox fail</span>` : ""}</div>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div class="card-title">Conclave 6-Plane Live Topology &amp; Process Health</div>
        <div class="toolbar">
          ${data.tailscale?.self?.dns_name ? `<span class="pill cyan">Tailnet: ${esc(data.tailscale.self.dns_name)}</span>` : ""}
          <span class="pill">Model: ${esc(cfg.lead_model || "default")}</span>
        </div>
      </div>
      <div class="card-body">${planeHtml}</div>
    </div>

    <div class="grid-3">
      <div class="card">
        <div class="card-head"><div class="card-title">Tasks (Last 48h)</div></div>
        <div class="card-body">${renderStackedBarSvg(data.charts?.task_hourly)}</div>
      </div>
      <div class="card">
        <div class="card-head"><div class="card-title">Top Brokered Tools (Allowed vs Denied)</div></div>
        <div class="card-body"><div class="bar-list">${toolsBars}</div></div>
      </div>
      <div class="card">
        <div class="card-head"><div class="card-title">WORM Audit Streams</div></div>
        <div class="card-body"><div class="bar-list">${streamBars}</div></div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-head">
          <div class="card-title">Recent Agent Tasks</div>
          <button class="btn sm ghost" data-nav="tasks">All Tasks →</button>
        </div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Task</th><th>Space</th><th>Role / User</th><th>Status</th><th class="num">Dur</th><th class="num">Cost</th></tr></thead>
            <tbody>
              ${(data.recent_tasks || []).map((t) => `
                <tr class="clickable" data-inspect-kind="task" data-inspect-id="${esc(t.task_id)}">
                  <td class="mono">${esc(t.task_id)}</td>
                  <td class="trunc" style="max-width:140px" title="${esc(t.space_name || t.space_id)}">${esc(t.space_name || t.space_id)}</td>
                  <td><span class="pill">${esc(t.agent_role)}</span> <span style="color:var(--muted)">${esc(t.requested_by)}</span></td>
                  <td>${statusPill(t.status)}</td>
                  <td class="num">${t.duration_secs != null ? `${t.duration_secs}s` : "—"}</td>
                  <td class="num">${t.cost != null ? fmtCost(t.cost) : "—"}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div class="card-title">Recent Warnings &amp; Errors Across Logs</div>
          <button class="btn sm ghost" data-nav="logs">Open Log Explorer →</button>
        </div>
        <div class="card-body flush tbl-wrap">
          ${(data.log_errors?.recent || []).length ? `
            <table class="tbl">
              <thead><tr><th>Service</th><th>Lvl</th><th>Message</th></tr></thead>
              <tbody>
                ${data.log_errors.recent.slice(0, 14).map((e) => `
                  <tr>
                    <td><span class="pill">${esc(e.service)}</span></td>
                    <td>${statusPill(e.level)}</td>
                    <td class="mono" style="font-size:11px;word-break:break-word">${formatLogMessage(e.raw.slice(0, 220))}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          ` : `<div class="empty-state">Zero recent warnings or errors in service log tails.</div>`}
        </div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-head"><div class="card-title">LLM Spend by Model (Pi Durable Harness)</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Model</th><th>Provider</th><th class="num">Tasks</th><th class="num">Turns</th><th class="num">Tokens</th><th class="num">Cost</th></tr></thead>
            <tbody>
              ${(data.llm?.by_model || []).map((m) => `
                <tr>
                  <td class="mono" style="font-size:11.5px">${esc(m.model)}</td>
                  <td><span class="pill">${esc(m.provider)}</span></td>
                  <td class="num">${fmtNum(m.tasks)}</td>
                  <td class="num">${fmtNum(m.turns)}</td>
                  <td class="num">${fmtNum(m.tokens)}</td>
                  <td class="num">${fmtCost(m.cost)}</td>
                </tr>
              `).join("") || `<tr><td colspan="6" class="empty-state">No harness LLM metrics yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><div class="card-title">Storage &amp; PostgreSQL Footprint</div><button class="btn sm ghost" data-nav="database">DB Console →</button></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Database / Store</th><th class="num">Size</th><th class="num">Tables / Files</th><th class="num">Conns</th></tr></thead>
            <tbody>
              ${(data.databases || []).map((d) => `
                <tr><td class="mono">${esc(d.name)}</td><td class="num">${fmtBytes(d.size_bytes)}</td><td class="num">${d.table_count} tbl</td><td class="num">${d.active_connections}</td></tr>
              `).join("")}
              ${(data.storage || []).map((s) => `
                <tr><td class="mono">.conclave/${esc(s.name)}</td><td class="num">${fmtBytes(s.size_bytes)}</td><td class="num">${fmtNum(s.file_count)} files</td><td class="num">—</td></tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  el.querySelectorAll("[data-jump-log]").forEach((btn) => {
    btn.addEventListener("click", () => ctx.goLogs(btn.dataset.jumpLog));
  });
  el.querySelectorAll("[data-nav]").forEach((btn) => {
    btn.addEventListener("click", () => ctx.navigate(btn.dataset.nav));
  });
}

// ============================================================================
// 2. LIVE LOG EXPLORER & MULTI-SERVICE TAILER
// ============================================================================
let activeLogEs = null;

export function cleanupLogsStream() {
  if (activeLogEs) {
    activeLogEs.close();
    activeLogEs = null;
  }
}

export async function renderLogs(el, ctx) {
  cleanupLogsStream();
  const filesData = await api("/api/logs/files");
  const files = filesData.files || [];

  const st = ctx.logState;
  if (!st.selectedServices) {
    st.selectedServices = new Set(files.map((f) => f.service));
  }

  el.innerHTML = `
    <div class="card">
      <div class="card-head">
        <div class="toolbar" style="flex:1">
          <button class="btn sm ${st.mode === "search" ? "active" : ""}" id="log-mode-search">Historical Search</button>
          <button class="btn sm ${st.mode === "live" ? "active" : ""}" id="log-mode-live">● Live Tail (SSE)</button>
          <input class="inp" id="log-q" style="min-width:240px;flex:1;max-width:420px" placeholder="Filter text or regex (e.g. t_5b72, 500, Traceback, denied)…" value="${esc(st.q)}" />
          <label style="display:inline-flex;align-items:center;gap:4px;font-size:11.8px;color:var(--soft)">
            <input type="checkbox" id="log-regex" ${st.regex ? "checked" : ""} /> Regex
          </label>
          <label style="display:inline-flex;align-items:center;gap:4px;font-size:11.8px;color:var(--soft)">
            <input type="checkbox" id="log-hide-health" ${st.hideHealth ? "checked" : ""} /> Hide /healthz
          </label>
          <label style="display:inline-flex;align-items:center;gap:4px;font-size:11.8px;color:var(--soft)">
            <input type="checkbox" id="log-http-err" ${st.httpErrors ? "checked" : ""} /> HTTP 4xx/5xx
          </label>
          <select class="sel" id="log-level">
            <option value="" ${!st.level ? "selected" : ""}>All levels</option>
            <option value="ERROR" ${st.level === "ERROR" ? "selected" : ""}>ERROR</option>
            <option value="WARN,ERROR" ${st.level === "WARN,ERROR" ? "selected" : ""}>WARN + ERROR</option>
            <option value="INFO" ${st.level === "INFO" ? "selected" : ""}>INFO</option>
          </select>
          <button class="btn sm primary" id="log-run-btn">${st.mode === "live" ? "Reconnect" : "Search"}</button>
        </div>
      </div>
      <div class="card-body" style="padding:9px 13px;border-bottom:1px solid var(--border);display:flex;flex-direction:column;gap:7px">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
          <div class="log-chips" id="log-svc-chips">
            <button class="btn sm ghost" id="log-all-btn">All</button>
            <button class="btn sm ghost" id="log-none-btn">None</button>
            ${files.map((f) => `
              <button class="log-chip ${st.selectedServices.has(f.service) ? "on" : ""}" data-svc="${esc(f.service)}" title="${fmtBytes(f.size_bytes)}">
                <span>${esc(f.service)}</span>
                <span style="opacity:0.6;font-size:10px">${fmtBytes(f.size_bytes)}</span>
              </button>
            `).join("")}
          </div>
          <div class="toolbar">
            <span id="log-stats" class="mono" style="font-size:11px;color:var(--muted)">—</span>
            ${st.selectedServices.size === 1 ? `<a class="btn sm" href="/api/logs/download/${esc([...st.selectedServices][0])}" target="_blank">↓ Download</a>` : ""}
            <button class="btn sm ghost" id="log-pause-btn" style="display:${st.mode === "live" ? "inline-flex" : "none"}">${st.paused ? "▶ Resume" : "❚❚ Pause"}</button>
            <button class="btn sm ghost" id="log-clear-btn">Clear</button>
          </div>
        </div>
      </div>
      <div class="log-console" id="log-console"><div class="loading-state">Loading logs…</div></div>
    </div>
  `;

  const consoleEl = el.querySelector("#log-console");
  const statsEl = el.querySelector("#log-stats");
  const qEl = el.querySelector("#log-q");

  function renderLine(entry) {
    const div = document.createElement("div");
    div.className = `log-row lvl-${entry.level}${entry.is_context ? " ctx" : ""}`;
    div.innerHTML = `
      <span class="log-svc" title="${esc(entry.service)}">${esc(entry.service)}</span>
      <span class="log-ln">${entry.line || ""}</span>
      <span class="log-lvl ${esc(entry.level)}">${esc(entry.level)}</span>
      <span class="log-msg">${formatLogMessage(entry.raw, st.q)}</span>
    `;
    return div;
  }

  async function runSearch() {
    cleanupLogsStream();
    consoleEl.innerHTML = `<div class="loading-state">Scanning service logs…</div>`;
    const svcs = [...st.selectedServices].join(",");
    const params = new URLSearchParams({
      services: svcs,
      q: st.q,
      regex: String(st.regex),
      levels: st.level,
      hide_health: String(st.hideHealth),
      http_errors_only: String(st.httpErrors),
      limit: "500",
    });
    try {
      const res = await api(`/api/logs/search?${params}`);
      consoleEl.innerHTML = "";
      if (!res.entries.length) {
        consoleEl.innerHTML = `<div class="empty-state">No matching log lines found. Try unchecking filters or clearing the query.</div>`;
      } else {
        const frag = document.createDocumentFragment();
        for (const e of res.entries) frag.appendChild(renderLine(e));
        consoleEl.appendChild(frag);
        consoleEl.scrollTop = consoleEl.scrollHeight;
      }
      statsEl.textContent = `${res.count} lines · scanned ${fmtBytes(res.scanned_bytes)} · E:${res.level_counts.ERROR || 0} W:${res.level_counts.WARN || 0}`;
    } catch (err) {
      consoleEl.innerHTML = `<div class="err-banner" style="margin:12px">${esc(err.message)}</div>`;
    }
  }

  function startStream() {
    cleanupLogsStream();
    consoleEl.innerHTML = "";
    const svcs = [...st.selectedServices].join(",");
    const params = new URLSearchParams({
      services: svcs,
      q: st.q,
      hide_health: String(st.hideHealth),
      initial: "100",
    });
    statsEl.textContent = "Connecting SSE live stream…";
    const es = new EventSource(`/api/logs/stream?${params}`);
    activeLogEs = es;
    let totalShown = 0;

    const appendEntries = (entries) => {
      if (st.paused) return;
      const atBottom = consoleEl.scrollHeight - consoleEl.scrollTop - consoleEl.clientHeight < 60;
      const frag = document.createDocumentFragment();
      for (const e of entries) {
        if (st.level && !st.level.split(",").includes(e.level)) continue;
        if (st.httpErrors && !(e.http_status && e.http_status >= 400)) continue;
        frag.appendChild(renderLine(e));
        totalShown++;
      }
      consoleEl.appendChild(frag);
      while (consoleEl.childElementCount > 1500) consoleEl.removeChild(consoleEl.firstChild);
      if (atBottom) consoleEl.scrollTop = consoleEl.scrollHeight;
      statsEl.textContent = `● LIVE · ${totalShown} lines streamed`;
    };

    es.addEventListener("init", (ev) => {
      const payload = JSON.parse(ev.data);
      appendEntries(payload.entries || []);
      consoleEl.scrollTop = consoleEl.scrollHeight;
    });
    es.addEventListener("lines", (ev) => {
      appendEntries(JSON.parse(ev.data));
    });
    es.onerror = () => {
      statsEl.textContent = "SSE reconnecting…";
    };
  }

  const execute = () => (st.mode === "live" ? startStream() : runSearch());

  el.querySelector("#log-mode-search").onclick = () => { st.mode = "search"; renderLogs(el, ctx); };
  el.querySelector("#log-mode-live").onclick = () => { st.mode = "live"; st.paused = false; renderLogs(el, ctx); };
  el.querySelector("#log-run-btn").onclick = () => {
    st.q = qEl.value.trim();
    st.regex = el.querySelector("#log-regex").checked;
    st.hideHealth = el.querySelector("#log-hide-health").checked;
    st.httpErrors = el.querySelector("#log-http-err").checked;
    st.level = el.querySelector("#log-level").value;
    execute();
  };
  qEl.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") el.querySelector("#log-run-btn").click();
  });
  el.querySelector("#log-all-btn").onclick = () => {
    st.selectedServices = new Set(files.map((f) => f.service));
    renderLogs(el, ctx);
  };
  el.querySelector("#log-none-btn").onclick = () => {
    st.selectedServices = new Set();
    renderLogs(el, ctx);
  };
  el.querySelectorAll("[data-svc]").forEach((chip) => {
    chip.addEventListener("click", (ev) => {
      const s = chip.dataset.svc;
      if (ev.shiftKey || ev.metaKey) {
        if (st.selectedServices.has(s)) st.selectedServices.delete(s);
        else st.selectedServices.add(s);
      } else {
        if (st.selectedServices.size === 1 && st.selectedServices.has(s)) {
          st.selectedServices = new Set(files.map((f) => f.service));
        } else {
          st.selectedServices = new Set([s]);
        }
      }
      renderLogs(el, ctx);
    });
  });
  el.querySelector("#log-pause-btn").onclick = () => {
    st.paused = !st.paused;
    el.querySelector("#log-pause-btn").textContent = st.paused ? "▶ Resume" : "❚❚ Pause";
  };
  el.querySelector("#log-clear-btn").onclick = () => { consoleEl.innerHTML = ""; };

  execute();
}

// ============================================================================
// 3. TASK EXPLORER & DEEP TASK X-RAY INSPECTOR
// ============================================================================
export async function renderTasks(el, ctx) {
  const f = ctx.taskFilters;
  const params = new URLSearchParams({
    status: f.status, role: f.role, requester: f.requester, q: f.q,
    root_only: String(f.rootOnly), limit: "100", offset: String(f.offset),
  });
  const data = await api(`/api/tasks?${params}`);

  el.innerHTML = `
    <div class="card">
      <div class="card-head">
        <div class="toolbar" style="flex:1">
          <input class="inp" id="tf-q" style="min-width:220px;flex:1;max-width:340px" placeholder="Search task_id, space, requester…" value="${esc(f.q)}" />
          <select class="sel" id="tf-status">
            <option value="">All statuses</option>
            ${["running", "done", "failed", "cancelled"].map((s) => `<option value="${s}" ${f.status === s ? "selected" : ""}>${s}</option>`).join("")}
          </select>
          <select class="sel" id="tf-role">
            <option value="">All roles</option>
            ${(data.facets?.roles || []).map((r) => `<option value="${esc(r)}" ${f.role === r ? "selected" : ""}>${esc(r)}</option>`).join("")}
          </select>
          <select class="sel" id="tf-req">
            <option value="">All users</option>
            ${(data.facets?.requesters || []).map((u) => `<option value="${esc(u)}" ${f.requester === u ? "selected" : ""}>${esc(u)}</option>`).join("")}
          </select>
          <label style="display:inline-flex;align-items:center;gap:4px;font-size:11.8px;color:var(--soft)">
            <input type="checkbox" id="tf-root" ${f.rootOnly ? "checked" : ""} /> Root tasks only
          </label>
          <button class="btn sm primary" id="tf-apply">Filter</button>
        </div>
        <span class="mono" style="font-size:11.5px;color:var(--muted)">${fmtNum(data.total)} tasks</span>
      </div>
      <div class="card-body flush tbl-wrap">
        <table class="tbl">
          <thead>
            <tr>
              <th>Task ID</th><th>Space</th><th>Role / User</th><th>Prompt / Model</th>
              <th>Status</th><th class="num">Steps</th><th class="num">Mints</th><th class="num">Reads</th>
              <th class="num">Tokens / Cost</th><th class="num">Dur</th><th>Created</th>
            </tr>
          </thead>
          <tbody>
            ${(data.tasks || []).map((t) => `
              <tr class="clickable" data-inspect-kind="task" data-inspect-id="${esc(t.task_id)}">
                <td class="mono">
                  ${esc(t.task_id)}
                  ${t.parent_task_id ? `<div style="font-size:10px;color:var(--muted)">↳ child of ${esc(t.parent_task_id.slice(0, 10))}…</div>` : (t.child_count ? `<div style="font-size:10px;color:var(--accent-ink)">+${t.child_count} delegate(s)</div>` : "")}
                </td>
                <td class="trunc" style="max-width:150px" title="${esc(t.space_name || t.space_id)}">
                  ${esc(t.space_name || t.space_id)}
                  <div style="font-size:10px;color:var(--muted)">${esc(t.space_kind || "")} · ep ${t.epoch}</div>
                </td>
                <td><span class="pill violet">${esc(t.agent_role)}</span><div style="font-size:11px;color:var(--muted)">${esc(t.requested_by)}</div></td>
                <td class="trunc" style="max-width:260px" title="${esc(t.first_prompt || "")}">
                  ${t.first_prompt ? esc(t.first_prompt) : `<span style="color:var(--muted)">—</span>`}
                  ${t.model ? `<div class="mono" style="font-size:10.3px;color:var(--muted)">${esc(t.model)}</div>` : ""}
                </td>
                <td>${statusPill(t.status)}</td>
                <td class="num">${t.step_count}${t.failed_steps ? ` <span style="color:var(--err-ink)">(${t.failed_steps}!)</span>` : ""}</td>
                <td class="num">${t.mint_count}${t.denied_count ? ` <span style="color:var(--err-ink)">(${t.denied_count}✕)</span>` : ""}</td>
                <td class="num">${t.read_count}</td>
                <td class="num">${t.total_tokens ? `${fmtNum(t.total_tokens)}<div style="font-size:10.5px;color:var(--ok-ink)">${fmtCost(t.total_cost)}</div>` : "—"}</td>
                <td class="num">${t.duration_secs != null ? `${t.duration_secs}s` : "—"}</td>
                <td style="white-space:nowrap;font-size:11.2px;color:var(--muted)" title="${esc(t.created_at)}">${fmtRelTime(t.created_at)}</td>
              </tr>
            `).join("") || `<tr><td colspan="11" class="empty-state">No tasks match these filters.</td></tr>`}
          </tbody>
        </table>
      </div>
    </div>
  `;

  const apply = () => {
    f.q = el.querySelector("#tf-q").value.trim();
    f.status = el.querySelector("#tf-status").value;
    f.role = el.querySelector("#tf-role").value;
    f.requester = el.querySelector("#tf-req").value;
    f.rootOnly = el.querySelector("#tf-root").checked;
    f.offset = 0;
    renderTasks(el, ctx);
  };
  el.querySelector("#tf-apply").onclick = apply;
  el.querySelector("#tf-q").addEventListener("keydown", (ev) => { if (ev.key === "Enter") apply(); });
}

export async function renderTaskXRay(bodyEl, taskId) {
  bodyEl.innerHTML = `<div class="loading-state">Loading full Task X-Ray for ${esc(taskId)}…</div>`;
  const d = await api(`/api/tasks/${encodeURIComponent(taskId)}`);
  const t = d.task;
  const hsum = d.harness?.summary;

  let activeTab = "waterfall";

  const draw = () => {
    bodyEl.innerHTML = `
      <div class="kpi-grid">
        <div class="kpi">
          <div class="kpi-label">Status &amp; Role</div>
          <div style="display:flex;gap:6px;align-items:center;margin-top:2px">${statusPill(t.status)} <span class="pill violet">${esc(t.agent_role)} v${t.agent_version}</span></div>
          <div class="kpi-sub">By <b>${esc(t.requested_by)}</b> · ${d.family.length} task node(s)</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Space &amp; Epoch</div>
          <div style="margin-top:2px">${entityLink(t.space_id, "space")}</div>
          <div class="kpi-sub">${esc(d.space?.name || "")} · epoch ${t.epoch} · ${d.permitted_labels.length} labels</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">LLM Spend &amp; Latency</div>
          <div class="kpi-val" style="font-size:17px">${hsum ? fmtCost(hsum.total_cost) : "—"}</div>
          <div class="kpi-sub">${hsum ? `${fmtNum(hsum.total_tokens)} tok · ${hsum.turns} turns · ${fmtMs(hsum.llm_duration_ms)}` : "No harness journal"}</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Security &amp; Taint</div>
          <div class="kpi-val" style="font-size:17px">${d.reads.length} reads · ${d.mints.length} mints</div>
          <div class="kpi-sub">
            ${d.mints.filter((m) => m.decision !== "allowed").length ? `<span style="color:var(--err-ink)">${d.mints.filter((m) => m.decision !== "allowed").length} denied</span>` : `<span style="color:var(--ok-ink)">0 denials</span>`}
            · ${entityLink(d.temporal_workflow_id, "workflow")}
          </div>
        </div>
      </div>

      ${d.family.length > 1 ? `
        <div class="card">
          <div class="card-head"><div class="card-title">Delegation Hierarchy (Root → Specialists)</div></div>
          <div class="card-body" style="display:flex;gap:8px;flex-wrap:wrap">
            ${d.family.map((ft) => `
              <div class="pill ${ft.task_id === taskId ? "accent" : ""}" style="padding:4px 9px;cursor:pointer" data-inspect-kind="task" data-inspect-id="${esc(ft.task_id)}">
                ${ft.parent_task_id ? "↳ " : "★ "}<b>${esc(ft.agent_role)}</b> · <span class="mono">${esc(ft.task_id)}</span> · ${statusPill(ft.status)} · ${ft.duration_secs}s
              </div>
            `).join("")}
          </div>
        </div>
      ` : ""}

      <div class="tabs">
        <button class="tab ${activeTab === "waterfall" ? "active" : ""}" data-tab="waterfall">Waterfall (${d.waterfall?.span_count || 0})</button>
        <button class="tab ${activeTab === "transcript" ? "active" : ""}" data-tab="transcript">Agent Transcript (${d.harness?.conversations?.length || 0})</button>
        <button class="tab ${activeTab === "steps" ? "active" : ""}" data-tab="steps">Steps &amp; Broker (${d.steps.length}/${d.mints.length})</button>
        <button class="tab ${activeTab === "ifc" ? "active" : ""}" data-tab="ifc">IFC Taint &amp; Scope (${d.reads.length})</button>
        <button class="tab ${activeTab === "sandboxes" ? "active" : ""}" data-tab="sandboxes">Sandboxes &amp; Artifacts (${d.sandboxes.length}/${d.artifacts.length})</button>
        <button class="tab ${activeTab === "audit" ? "active" : ""}" data-tab="audit">Audit &amp; Logs (${d.audit_events.length}/${d.correlated_logs.length})</button>
      </div>

      <div id="xray-tab-panel"></div>
    `;

    bodyEl.querySelectorAll(".tab").forEach((btn) => {
      btn.addEventListener("click", () => { activeTab = btn.dataset.tab; draw(); });
    });

    const panel = bodyEl.querySelector("#xray-tab-panel");

    if (activeTab === "waterfall") {
      panel.innerHTML = `
        <div class="card">
          <div class="card-head">
            <div class="card-title">End-to-End Synthesized Execution Waterfall</div>
            <span class="mono" style="font-size:11px;color:var(--muted)">Total ${fmtMs(d.waterfall?.total_duration_ms)}</span>
          </div>
          <div class="card-body">${renderWaterfall(d.waterfall, "task-wf-detail")}</div>
        </div>
        ${d.otlp_traces.length ? `
          <div class="card" style="margin-top:10px">
            <div class="card-head"><div class="card-title">Captured OTLP Distributed Traces</div></div>
            <div class="card-body">
              ${d.otlp_traces.map((tr) => `<button class="btn sm" data-inspect-kind="trace" data-inspect-id="${esc(tr.trace_id)}">${esc(tr.trace_id.slice(0, 16))}… (${tr.span_count} spans · ${fmtMs(tr.duration_ms)})</button>`).join(" ")}
            </div>
          </div>
        ` : ""}
      `;
      bindWaterfallClicks(panel, d.waterfall?.spans || []);
    } else if (activeTab === "transcript") {
      if (!d.harness?.found) {
        panel.innerHTML = `<div class="empty-state">No Pi Durable harness journal found on disk for <code>${esc(d.root_task_id)}</code>.</div>`;
      } else {
        panel.innerHTML = d.harness.conversations.map((conv) => `
          <div class="card" style="margin-bottom:12px">
            <div class="card-head">
              <div class="card-title">
                Conversation #${conv.conversation_id} · <span class="pill violet">${esc(conv.role)}</span>
                ${conv.task_id ? `<span class="mono" style="font-size:11px;color:var(--muted)">${esc(conv.task_id)}</span>` : ""}
              </div>
              <div class="mono" style="font-size:11px;color:var(--muted)">
                ${conv.turns} turns · ${conv.tool_calls} tools${conv.tool_errors ? ` (${conv.tool_errors} err)` : ""} · ${fmtNum(conv.total_tokens)} tok · ${fmtCost(conv.total_cost)}
              </div>
            </div>
            <div class="card-body">
              ${conv.entries.map((ent) => {
                if (ent.kind === "pi.system") {
                  return `
                    <details class="turn-card">
                      <summary class="turn-head" style="cursor:pointer">
                        <span><b>SYSTEM PROMPT</b> · ${Object.keys(ent.sections || {}).length} injected context section(s)</span>
                        <span class="mono" style="color:var(--muted)">seq #${ent.seq}</span>
                      </summary>
                      <div class="turn-body">
                        ${ent.content ? renderJsonPre(ent.content) : ""}
                        ${Object.entries(ent.sections || {}).map(([sk, sv]) => `
                          <div><div style="font-size:11px;font-weight:650;margin-bottom:3px">Section: <code>${esc(sk)}</code></div>${renderJsonPre(sv)}</div>
                        `).join("")}
                      </div>
                    </details>
                  `;
                }
                if (ent.kind === "pi.user") {
                  return `
                    <div class="turn-card">
                      <div class="turn-head"><span><b>USER INPUT</b></span><span class="mono" style="color:var(--muted)">${fmtTime(ent.timestamp)}</span></div>
                      <div class="turn-body">${renderJsonPre(ent.content)}</div>
                    </div>
                  `;
                }
                if (ent.kind === "pi.assistant") {
                  const u = ent.usage || {};
                  return `
                    <div class="turn-card">
                      <div class="turn-head">
                        <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                          <b>ASSISTANT</b>
                          <span class="pill accent">${esc(ent.model || "model")}</span>
                          <span class="pill">${esc(ent.provider || "")}</span>
                          ${statusPill(ent.stop_reason || "ok")}
                        </div>
                        <div class="mono" style="font-size:11px;color:var(--muted)">
                          ${fmtMs(ent.duration_ms)} · in:${fmtNum(u.input)} out:${fmtNum(u.output)} cacheR:${fmtNum(u.cacheRead)} · ${fmtCost(u.cost?.total)}
                        </div>
                      </div>
                      <div class="turn-body">
                        ${(ent.blocks || []).map((b) => {
                          if (b.type === "thinking") {
                            return `<details class="thinking-box"><summary style="cursor:pointer;font-size:11.5px;font-weight:600">Thinking block (${b.text.length} chars)</summary><pre class="code" style="margin-top:6px">${esc(b.text)}</pre></details>`;
                          }
                          if (b.type === "toolCall") {
                            return `
                              <div class="tool-call-box">
                                <div style="display:flex;justify-content:space-between;font-size:11.5px;margin-bottom:4px">
                                  <span><b>Tool Call:</b> <code class="mono">${esc(b.name)}</code></span>
                                  <span class="mono" style="color:var(--muted)">${esc(b.id || "")}</span>
                                </div>
                                ${renderJsonPre(b.arguments)}
                              </div>
                            `;
                          }
                          return `<div style="white-space:pre-wrap;font-size:12.6px">${esc(b.text || JSON.stringify(b))}</div>`;
                        }).join("")}
                      </div>
                    </div>
                  `;
                }
                if (ent.kind === "pi.tool-result") {
                  return `
                    <details class="tool-res-box ${ent.is_error ? "err" : ""}" style="margin-bottom:8px" ${ent.is_error ? "open" : ""}>
                      <summary style="cursor:pointer;display:flex;justify-content:space-between;align-items:center;font-size:11.8px">
                        <span><b>Tool Result:</b> <code class="mono">${esc(ent.tool_name)}</code> ${ent.is_error ? statusPill("error") : statusPill("ok")}</span>
                        <span class="mono" style="color:var(--muted)">${fmtMs(ent.duration_ms)} · ${fmtNum(ent.output_chars)} chars</span>
                      </summary>
                      <div style="margin-top:7px;display:flex;flex-direction:column;gap:6px">
                        ${Object.keys(ent.details || {}).length ? `<div><div style="font-size:10.5px;color:var(--muted);margin-bottom:2px">Details / Labels / Artifacts</div>${renderJsonPre(ent.details)}</div>` : ""}
                        <div><div style="font-size:10.5px;color:var(--muted);margin-bottom:2px">Output${ent.output_truncated ? " (truncated to 12k chars)" : ""}</div><pre class="code">${esc(ent.output)}</pre></div>
                      </div>
                    </details>
                  `;
                }
                return `<div class="turn-card"><div class="turn-body">${renderJsonPre(ent)}</div></div>`;
              }).join("")}
            </div>
          </div>
        `).join("") + (d.harness.docs?.length ? `
          <details class="card">
            <summary class="card-head" style="cursor:pointer"><div class="card-title">Pi Durable Sidecar Documents (${d.harness.docs.length})</div></summary>
            <div class="card-body">${renderJsonPre(d.harness.docs)}</div>
          </details>
        ` : "");
      }
    } else if (activeTab === "steps") {
      panel.innerHTML = `
        <div class="card" style="margin-bottom:12px">
          <div class="card-head"><div class="card-title">Durable Tool Steps (conclave_agents.task_step)</div></div>
          <div class="card-body flush tbl-wrap">
            <table class="tbl">
              <thead><tr><th>Time</th><th>Role</th><th>Tool</th><th>Label</th><th>Replay</th><th>Status</th><th class="num">Dur</th></tr></thead>
              <tbody>
                ${d.steps.map((s) => `
                  <tr>
                    <td class="mono" style="font-size:11px">${fmtTime(s.created_at)}</td>
                    <td><span class="pill violet">${esc(s.role)}</span></td>
                    <td class="mono">${esc(s.tool)}</td>
                    <td>${esc(s.label)}</td>
                    <td>${s.replay_safe ? `<span class="pill ok">safe</span>` : `<span class="pill warn">unsafe</span>`}</td>
                    <td>${statusPill(s.status)}</td>
                    <td class="num">${s.duration_secs}s</td>
                  </tr>
                `).join("") || `<tr><td colspan="7" class="empty-state">No task_step rows.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card" style="margin-bottom:12px">
          <div class="card-head"><div class="card-title">KMS Broker Token Mints (token_mint_log)</div></div>
          <div class="card-body flush tbl-wrap">
            <table class="tbl">
              <thead><tr><th>Time</th><th>Task</th><th>Tool</th><th>Decision</th><th>Reason</th><th>JTI</th></tr></thead>
              <tbody>
                ${d.mints.map((m) => `
                  <tr>
                    <td class="mono" style="font-size:11px">${fmtTime(m.created_at)}</td>
                    <td class="mono" style="font-size:11px">${esc(m.task_id)}</td>
                    <td class="mono">${esc(m.tool)}</td>
                    <td>${statusPill(m.decision)}</td>
                    <td style="color:var(--err-ink)">${esc(m.reason || "—")}</td>
                    <td class="mono" style="font-size:10.5px;color:var(--muted)">${esc(m.jti)}</td>
                  </tr>
                `).join("") || `<tr><td colspan="6" class="empty-state">No broker mint records for this task.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>

        ${(d.approvals.length || d.steers.length || d.parked_calls.length || d.outbox.length) ? `
          <div class="card">
            <div class="card-head"><div class="card-title">Approvals, Parked Calls, Steers &amp; Outbox</div></div>
            <div class="card-body">${renderJsonPre({ approvals: d.approvals, parked_calls: d.parked_calls, steers: d.steers, lease: d.lease, outbox: d.outbox })}</div>
          </div>
        ` : ""}
      `;
    } else if (activeTab === "ifc") {
      panel.innerHTML = `
        <div class="card" style="margin-bottom:12px">
          <div class="card-head"><div class="card-title">Epoch Scope &amp; Permitted Labels (Epoch ${t.epoch})</div></div>
          <div class="card-body">
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px">
              ${d.permitted_labels.map((l) => `<span class="pill cyan">L${l.label_id}: ${esc(l.display)}</span>`).join("") || `<span class="muted">No permitted labels</span>`}
            </div>
            <div class="mono" style="font-size:11px;color:var(--muted)">
              Participants: ${(d.epoch?.participants || []).join(", ") || "—"} · Hash: ${esc(d.epoch?.plabels_hash || "—")}
            </div>
          </div>
        </div>
        <div class="card">
          <div class="card-head"><div class="card-title">IFC Taint &amp; Citation Read Ledger (${d.reads.length})</div></div>
          <div class="card-body flush tbl-wrap">
            <table class="tbl">
              <thead><tr><th>Time</th><th>Server</th><th>Object Ref</th><th>Label</th><th>Evidence</th></tr></thead>
              <tbody>
                ${d.reads.map((r) => `
                  <tr>
                    <td class="mono" style="font-size:11px">${fmtTime(r.read_at)}</td>
                    <td><span class="pill">${esc(r.server)}</span></td>
                    <td class="mono" style="font-size:11.5px">${esc(r.object_ref || "—")}</td>
                    <td><span class="pill cyan">L${r.label_id}: ${esc(r.label_display)}</span></td>
                    <td class="mono" style="font-size:10.8px;max-width:340px;word-break:break-word">${esc(JSON.stringify(r.evidence || {}))}</td>
                  </tr>
                `).join("") || `<tr><td colspan="5" class="empty-state">No IFC reads logged for this task.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      `;
    } else if (activeTab === "sandboxes") {
      const sbxSessions = d.sandbox_sessions || [];
      panel.innerHTML = `
        ${sbxSessions.length ? `
          <div class="card" style="margin-bottom:12px">
            <div class="card-head"><div class="card-title">Python Sessions (${sbxSessions.length})</div></div>
            <div class="card-body flush tbl-wrap">
              <table class="tbl">
                <thead><tr><th>Session ID</th><th>Scope</th><th>State</th><th>Current Sandbox</th><th class="num">Cells</th><th>Last Used</th></tr></thead>
                <tbody>
                  ${sbxSessions.map((s) => `
                    <tr class="clickable" data-inspect-kind="sandbox_session" data-inspect-id="${esc(s.session_id)}">
                      <td>${entityLink(s.session_id, "sandbox_session")}</td>
                      <td class="mono" style="font-size:11px">${esc(s.scope_key)}</td>
                      <td>${statusPill(s.state)}</td>
                      <td>${s.sandbox_id ? entityLink(s.sandbox_id, "sandbox") : "—"}</td>
                      <td class="num">${s.cells || 0}</td>
                      <td class="mono" style="font-size:11px">${fmtTime(s.last_used_at)}</td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          </div>
        ` : ""}
        <div class="card" style="margin-bottom:12px">
          <div class="card-head"><div class="card-title">Sandboxes (${d.sandboxes.length}) &amp; Execution Events (${d.sandbox_events.length})</div></div>
          <div class="card-body flush tbl-wrap">
            <table class="tbl">
              <thead><tr><th>Sandbox ID</th><th>Backend</th><th>Template</th><th>Status</th><th>Last Used</th></tr></thead>
              <tbody>
                ${d.sandboxes.map((s) => `
                  <tr class="clickable" data-inspect-kind="sandbox" data-inspect-id="${esc(s.sandbox_id)}">
                    <td>${entityLink(s.sandbox_id, "sandbox")}</td>
                    <td>${esc(s.backend)}</td>
                    <td>${esc(s.template)}</td>
                    <td>${statusPill(s.status)}</td>
                    <td class="mono" style="font-size:11px">${fmtTime(s.last_used_at)}</td>
                  </tr>
                `).join("") || `<tr><td colspan="5" class="empty-state">No sandboxes claimed by this task.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
        ${d.sandbox_events.length ? `
          <div class="card" style="margin-bottom:12px">
            <div class="card-head"><div class="card-title">Sandbox Events</div></div>
            <div class="card-body flush tbl-wrap">
              <table class="tbl">
                <thead><tr><th>Time</th><th>Sandbox</th><th>Tool</th><th>Detail</th></tr></thead>
                <tbody>
                  ${d.sandbox_events.map((e) => `
                    <tr>
                      <td class="mono" style="font-size:11px">${fmtTime(e.at)}</td>
                      <td>${entityLink(e.sandbox_id, "sandbox")}</td>
                      <td class="mono">${esc(e.tool)}</td>
                      <td class="mono" style="font-size:11px;word-break:break-word">${esc(JSON.stringify(e.detail))}</td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          </div>
        ` : ""}
        <div class="card">
          <div class="card-head"><div class="card-title">Artifacts Produced (${d.artifacts.length})</div></div>
          <div class="card-body flush tbl-wrap">
            <table class="tbl">
              <thead><tr><th>Artifact ID</th><th>Name</th><th>Kind</th><th>Version</th><th class="num">Size</th><th>Labels</th></tr></thead>
              <tbody>
                ${d.artifacts.map((a) => `
                  <tr>
                    <td class="mono">${esc(a.artifact_id)}</td>
                    <td>${esc(a.title || a.name)}</td>
                    <td><span class="pill">${esc(a.kind)}</span></td>
                    <td class="mono">v${a.version || 1}</td>
                    <td class="num">${fmtBytes(a.size_bytes)}</td>
                    <td class="mono" style="font-size:11px">${(a.label_ids || []).map((l) => `L${l}`).join(", ") || "—"}</td>
                  </tr>
                `).join("") || `<tr><td colspan="6" class="empty-state">No artifacts produced.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      `;
    } else if (activeTab === "audit") {
      panel.innerHTML = `
        <div class="card" style="margin-bottom:12px">
          <div class="card-head"><div class="card-title">Correlated Service Log Lines (${d.correlated_logs.length})</div></div>
          <div class="card-body flush" style="max-height:280px;overflow-y:auto;background:var(--log-bg);font-family:var(--font-mono);font-size:11.3px">
            ${d.correlated_logs.map((e) => `
              <div class="log-row lvl-${esc(e.level)}">
                <span class="log-svc">${esc(e.service)}</span>
                <span class="log-lvl ${esc(e.level)}">${esc(e.level)}</span>
                <span class="log-msg">${formatLogMessage(e.raw, d.root_task_id)}</span>
              </div>
            `).join("") || `<div class="empty-state">No raw service log lines explicitly contained ${esc(d.root_task_id)}.</div>`}
          </div>
        </div>
        <div class="card">
          <div class="card-head"><div class="card-title">Correlated WORM Audit Events (${d.audit_events.length})</div></div>
          <div class="card-body flush tbl-wrap">
            <table class="tbl">
              <thead><tr><th>Seq</th><th>Time</th><th>Stream</th><th>Op</th><th>Record ID</th><th>Exported</th></tr></thead>
              <tbody>
                ${d.audit_events.map((a) => `
                  <tr>
                    <td class="mono">#${a.seq}</td>
                    <td class="mono" style="font-size:11px">${fmtTime(a.recorded_at)}</td>
                    <td><span class="pill">${esc(a.stream)}</span></td>
                    <td>${esc(a.op)}</td>
                    <td class="mono" style="font-size:11px">${esc(a.record_id)}</td>
                    <td>${statusPill(String(a.exported))}</td>
                  </tr>
                `).join("") || `<tr><td colspan="6" class="empty-state">No matching audit_event rows.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      `;
    }
  };

  draw();
}

// ============================================================================
// 4. DISTRIBUTED TRACES (OTLP RECEIVER + SYNTHESIZED MAZE WATERFALLS)
// ============================================================================
export async function renderTraces(el, ctx) {
  const f = ctx.traceFilters;
  const params = new URLSearchParams({
    service: f.service, q: f.q, errors_only: String(f.errorsOnly), limit: "60",
  });
  const data = await api(`/api/traces?${params}`);
  const otlp = data.otlp || { total_spans: 0, traces: [], services: [] };

  el.innerHTML = `
    <div class="info-banner" style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
      <div>
        <b>Built-in OTLP/HTTP Collector Active:</b> Accepts JSON &amp; Protobuf traces at <code>POST ${esc(data.otlp_endpoint)}/v1/traces</code>
        (currently storing <b>${fmtNum(otlp.total_spans)}</b> OTLP spans).
        Services started with <code>OTEL_EXPORTER_OTLP_ENDPOINT=${esc(data.otlp_endpoint)}</code> stream here automatically.
      </div>
      <div class="toolbar">
        <button class="btn sm ${f.tab === "synthesized" ? "active" : ""}" id="tr-tab-synth">Synthesized Task Waterfalls (${data.synthesized_tasks.length})</button>
        <button class="btn sm ${f.tab === "otlp" ? "active" : ""}" id="tr-tab-otlp">Live OTLP Traces (${otlp.traces.length})</button>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div class="toolbar" style="flex:1">
          <input class="inp" id="tr-q" style="min-width:220px;flex:1;max-width:340px" placeholder="Search trace, task_id, span, service…" value="${esc(f.q)}" />
          <label style="display:inline-flex;align-items:center;gap:4px;font-size:11.8px;color:var(--soft)">
            <input type="checkbox" id="tr-err" ${f.errorsOnly ? "checked" : ""} /> Errors only
          </label>
          <button class="btn sm primary" id="tr-go">Filter</button>
        </div>
      </div>
      <div class="card-body flush tbl-wrap">
        ${f.tab === "otlp" ? `
          <table class="tbl">
            <thead><tr><th>Trace ID</th><th>Root Span</th><th>Services</th><th>Task</th><th class="num">Spans</th><th class="num">Errors</th><th class="num">Duration</th><th>Started</th></tr></thead>
            <tbody>
              ${otlp.traces.map((tr) => `
                <tr class="clickable" data-inspect-kind="trace" data-inspect-id="${esc(tr.trace_id)}">
                  <td class="mono">${esc(tr.trace_id.slice(0, 16))}…</td>
                  <td>${esc(tr.root_name)}</td>
                  <td>${tr.services.map((s) => `<span class="pill">${esc(s)}</span>`).join(" ")}</td>
                  <td>${tr.task_id ? entityLink(tr.task_id, "task") : "—"}</td>
                  <td class="num">${tr.span_count}</td>
                  <td class="num">${tr.error_count ? `<span class="pill err">${tr.error_count}</span>` : "0"}</td>
                  <td class="num">${fmtMs(tr.duration_ms)}</td>
                  <td style="font-size:11.2px;color:var(--muted)">${fmtTime(tr.start_time_ms)}</td>
                </tr>
              `).join("") || `<tr><td colspan="8" class="empty-state">No OTLP spans ingested yet. Restart services with <code>OTEL_EXPORTER_OTLP_ENDPOINT=${esc(data.otlp_endpoint)}</code> or inspect Synthesized Task Waterfalls!</td></tr>`}
            </tbody>
          </table>
        ` : `
          <table class="tbl">
            <thead><tr><th>Root Task Trace</th><th>Space</th><th>Requester</th><th>Prompt / Model</th><th>Status</th><th class="num">Nodes</th><th class="num">Tools</th><th class="num">Mints/Reads</th><th class="num">Duration</th><th>Started</th></tr></thead>
            <tbody>
              ${(data.synthesized_tasks || []).map((t) => `
                <tr class="clickable" data-inspect-kind="task" data-inspect-id="${esc(t.task_id)}">
                  <td class="mono">${esc(t.task_id)}</td>
                  <td class="trunc" style="max-width:140px">${esc(t.space_name || t.space_id)}</td>
                  <td>${esc(t.requested_by)}</td>
                  <td class="trunc" style="max-width:250px">${esc(t.prompt || "—")}${t.model ? `<div class="mono" style="font-size:10.3px;color:var(--muted)">${esc(t.model)}</div>` : ""}</td>
                  <td>${statusPill(t.status)}</td>
                  <td class="num">${t.task_nodes}</td>
                  <td class="num">${t.tool_calls ?? "—"}${t.tool_errors ? ` <span style="color:var(--err-ink)">(${t.tool_errors}!)</span>` : ""}</td>
                  <td class="num">${t.mint_count} / ${t.read_count}</td>
                  <td class="num">${fmtMs(t.duration_ms)}</td>
                  <td style="font-size:11.2px;color:var(--muted)">${fmtRelTime(t.created_at)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        `}
      </div>
    </div>
  `;

  el.querySelector("#tr-tab-synth").onclick = () => { f.tab = "synthesized"; renderTraces(el, ctx); };
  el.querySelector("#tr-tab-otlp").onclick = () => { f.tab = "otlp"; renderTraces(el, ctx); };
  const apply = () => {
    f.q = el.querySelector("#tr-q").value.trim();
    f.errorsOnly = el.querySelector("#tr-err").checked;
    renderTraces(el, ctx);
  };
  el.querySelector("#tr-go").onclick = apply;
  el.querySelector("#tr-q").addEventListener("keydown", (ev) => { if (ev.key === "Enter") apply(); });
}

export async function renderOtlpTraceDetail(bodyEl, traceId) {
  bodyEl.innerHTML = `<div class="loading-state">Loading OTLP trace ${esc(traceId)}…</div>`;
  const tr = await api(`/api/traces/${encodeURIComponent(traceId)}`);
  bodyEl.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Spans</div><div class="kpi-val">${tr.span_count}</div></div>
      <div class="kpi"><div class="kpi-label">Total Duration</div><div class="kpi-val">${fmtMs(tr.total_duration_ms)}</div></div>
      <div class="kpi"><div class="kpi-label">Start Time</div><div class="kpi-val" style="font-size:14px">${fmtTime(tr.start_time_ms)}</div></div>
    </div>
    <div class="card">
      <div class="card-head"><div class="card-title">OTLP Span Waterfall</div></div>
      <div class="card-body">${renderWaterfall(tr, "otlp-wf-detail")}</div>
    </div>
  `;
  bindWaterfallClicks(bodyEl, tr.spans || []);
}
