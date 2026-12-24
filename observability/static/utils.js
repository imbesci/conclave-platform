// Shared API client, formatters, entity-ID linkifier, inline SVG charts & waterfall renderer.

export async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  const text = await res.text();
  let data;
  try { data = JSON.parse(text); } catch { data = text; }
  if (!res.ok) {
    const msg = (data && data.detail) ? (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)) : `HTTP ${res.status}`;
    throw new Error(msg);
  }
  return data;
}

export function esc(s) {
  return String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function fmtBytes(b) {
  const n = Number(b || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function fmtNum(n) {
  return Number(n || 0).toLocaleString();
}

export function fmtCost(c) {
  const v = Number(c || 0);
  if (v === 0) return "$0.00";
  if (v < 0.01) return `$${v.toFixed(4)}`;
  return `$${v.toFixed(2)}`;
}

export function fmtMs(ms) {
  const n = Number(ms || 0);
  if (n < 1000) return `${Math.round(n)}ms`;
  if (n < 60000) return `${(n / 1000).toFixed(2)}s`;
  return `${(n / 60000).toFixed(1)}m`;
}

export function fmtTime(iso) {
  if (!iso) return "—";
  const d = typeof iso === "number" ? new Date(iso) : new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString(undefined, {
    month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  });
}

export function fmtRelTime(iso) {
  if (!iso) return "—";
  const d = typeof iso === "number" ? new Date(iso) : new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 0) return fmtTime(iso);
  if (diff < 60) return `${Math.round(diff)}s ago`;
  if (diff < 3600) return `${Math.round(diff / 60)}m ago`;
  if (diff < 86400) return `${(diff / 3600).toFixed(1)}h ago`;
  return `${(diff / 86400).toFixed(1)}d ago`;
}

export function statusPill(status) {
  const s = String(status || "unknown").toLowerCase();
  let cls = "";
  if (["done", "healthy", "ok", "allowed", "approved", "sent", "completed", "active", "true"].includes(s)) cls = "ok";
  else if (["running", "pending", "waiting", "queued", "degraded", "warn", "warning"].includes(s)) cls = "warn";
  else if (["failed", "error", "denied", "declined", "cancelled", "canceled", "stopped", "expired", "revoked", "terminated", "false"].includes(s)) cls = "err";
  else cls = "accent";
  return `<span class="pill ${cls}">${esc(status)}</span>`;
}

export function entityLink(id, kindOverride = null) {
  if (!id) return `<span class="muted">—</span>`;
  const s = String(id);
  let kind = kindOverride;
  if (!kind) {
    if (s.startsWith("t_")) kind = "task";
    else if (s.startsWith("sp_") || s.startsWith("ps_") || s.startsWith("personal_") || s.startsWith("div-")) kind = "space";
    else if (s.startsWith("sbx_")) kind = "sandbox";
    else if (s.startsWith("conclave-task-")) kind = "workflow";
    else if (s.startsWith("aud_")) kind = "audit_export";
    else return `<code class="mono">${esc(s)}</code>`;
  }
  return `<button class="entity-link" data-inspect-kind="${esc(kind)}" data-inspect-id="${esc(s)}">${esc(s)}</button>`;
}

const LOG_ID_RE = /\b((?:t|sp|ps|sbx|aud)_[a-f0-9]{12,24})\b/g;

export function formatLogMessage(raw, highlightTerm = "") {
  let html = esc(raw);
  if (highlightTerm && highlightTerm.length >= 2) {
    try {
      const safe = highlightTerm.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      html = html.replace(new RegExp(safe, "gi"), (m) => `<mark>${m}</mark>`);
    } catch { /* ignore */ }
  }
  html = html.replace(LOG_ID_RE, (m) => {
    const kind = m.startsWith("t_") ? "task" : (m.startsWith("sbx_") ? "sandbox" : (m.startsWith("aud_") ? "audit_export" : "space"));
    return `<button class="entity-link" data-inspect-kind="${kind}" data-inspect-id="${m}">${m}</button>`;
  });
  return html;
}

export function renderJsonPre(obj) {
  return `<pre class="code">${esc(typeof obj === "string" ? obj : JSON.stringify(obj, null, 2))}</pre>`;
}

export function renderStackedBarSvg(buckets) {
  if (!buckets || !buckets.length) {
    return `<div class="empty-state">No task activity in the last 48 hours.</div>`;
  }
  const W = 540, H = 138, padL = 28, padB = 22, padT = 8, padR = 8;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const totals = buckets.map((b) => (b.done || 0) + (b.failed || 0) + (b.cancelled || 0) + (b.running || 0));
  const maxVal = Math.max(1, ...totals);
  const bw = Math.max(4, (plotW / buckets.length) - 2);

  let bars = "";
  let xLabels = "";
  const step = Math.max(1, Math.ceil(buckets.length / 6));

  buckets.forEach((b, i) => {
    const x = padL + i * (plotW / buckets.length);
    const parts = [
      { k: "done", c: "#22c55e" },
      { k: "running", c: "#3b82f6" },
      { k: "cancelled", c: "#f59e0b" },
      { k: "failed", c: "#ef4444" },
    ];
    let y = padT + plotH;
    const tip = `${fmtTime(b.bucket)} — done:${b.done} failed:${b.failed} cancelled:${b.cancelled} running:${b.running}`;
    parts.forEach(({ k, c }) => {
      const v = b[k] || 0;
      if (!v) return;
      const h = Math.max(1.5, (v / maxVal) * plotH);
      y -= h;
      bars += `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" fill="${c}" rx="1.5"><title>${esc(tip)}</title></rect>`;
    });
    if (i % step === 0) {
      const lbl = new Date(b.bucket).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
      xLabels += `<text x="${(x + bw / 2).toFixed(1)}" y="${H - 5}" text-anchor="middle" fill="currentColor" opacity="0.55" font-size="9.5" font-family="monospace">${lbl}</text>`;
    }
  });

  const yLines = [0, 0.5, 1].map((f) => {
    const y = padT + plotH * (1 - f);
    const val = Math.round(maxVal * f);
    return `
      <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="currentColor" opacity="0.1" />
      <text x="${padL - 4}" y="${(y + 3).toFixed(1)}" text-anchor="end" fill="currentColor" opacity="0.55" font-size="9.5" font-family="monospace">${val}</text>
    `;
  }).join("");

  return `
    <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block">
      ${yLines}
      ${bars}
      ${xLabels}
    </svg>
    <div style="display:flex;gap:12px;font-size:11px;color:var(--muted);margin-top:4px">
      <span><span class="dot" style="background:#22c55e"></span> Done</span>
      <span><span class="dot" style="background:#3b82f6"></span> Running</span>
      <span><span class="dot" style="background:#f59e0b"></span> Cancelled</span>
      <span><span class="dot" style="background:#ef4444"></span> Failed</span>
    </div>
  `;
}

export function renderWaterfall(wf, containerId = "wf-detail") {
  if (!wf || !wf.spans || !wf.spans.length) {
    return `<div class="empty-state">No timeline spans available.</div>`;
  }
  const total = Math.max(1, wf.total_duration_ms || 1);
  const rowsHtml = wf.spans.map((sp, i) => {
    const leftPct = Math.min(99, Math.max(0, (sp.offset_ms / total) * 100));
    const widthPct = Math.min(100 - leftPct, Math.max(0.8, (sp.duration_ms / total) * 100));
    const cat = sp.category || (sp.service || "task");
    const isErr = sp.status === "ERROR";
    const indent = sp.parent_id ? 14 : 0;
    return `
      <div class="wf-row" data-wf-idx="${i}" data-wf-target="${esc(containerId)}">
        <div class="wf-label" style="padding-left:${indent}px" title="${esc(sp.name)}">
          <span class="pill ${isErr ? "err" : ""}" style="font-size:9.8px;padding:0 5px">${esc(sp.service || cat)}</span>
          <span class="wf-name">${esc(sp.name)}</span>
        </div>
        <div class="wf-track">
          <div class="wf-bar cat-${esc(cat)} ${isErr ? "err" : ""}" style="left:${leftPct.toFixed(2)}%;width:${widthPct.toFixed(2)}%" title="${esc(sp.name)} (${fmtMs(sp.duration_ms)} at +${fmtMs(sp.offset_ms)})"></div>
        </div>
        <div class="wf-dur">${fmtMs(sp.duration_ms)}</div>
      </div>
    `;
  }).join("");

  return `
    <div class="wf-container">
      <div class="wf-header">
        <div>Span (${wf.spans.length} total)</div>
        <div style="display:flex;justify-content:space-between">
          <span>0ms</span><span>${fmtMs(total * 0.25)}</span><span>${fmtMs(total * 0.5)}</span><span>${fmtMs(total * 0.75)}</span><span>${fmtMs(total)}</span>
        </div>
        <div style="text-align:right">Duration</div>
      </div>
      ${rowsHtml}
    </div>
    <div id="${esc(containerId)}" style="margin-top:8px"></div>
  `;
}

export function bindWaterfallClicks(rootEl, spans) {
  rootEl.querySelectorAll(".wf-row").forEach((row) => {
    row.addEventListener("click", () => {
      rootEl.querySelectorAll(".wf-row.selected").forEach((r) => r.classList.remove("selected"));
      row.classList.add("selected");
      const idx = Number(row.dataset.wfIdx);
      const sp = spans[idx];
      const box = rootEl.querySelector(`#${CSS.escape(row.dataset.wfTarget)}`);
      if (box && sp) {
        box.innerHTML = `
          <div class="card">
            <div class="card-head">
              <div class="card-title">${esc(sp.name)} ${statusPill(sp.status)}</div>
              <span class="mono" style="font-size:11px;color:var(--muted)">offset +${fmtMs(sp.offset_ms)} · dur ${fmtMs(sp.duration_ms)}</span>
            </div>
            <div class="card-body">${renderJsonPre(sp.meta || sp.attributes || sp)}</div>
          </div>
        `;
      }
    });
  });
}
