// Infrastructure & Governance views: WORM Audit, Security/IFC, Sandboxes, Temporal/Workflows, Spaces, SQL/DB.

import {
  api,
  entityLink,
  esc,
  fmtBytes,
  fmtNum,
  fmtRelTime,
  fmtTime,
  renderJsonPre,
  statusPill,
} from "./utils.js";

// ============================================================================
// 5. WORM AUDIT TRAIL & CRYPTOGRAPHIC VERIFIER
// ============================================================================
export async function renderAudit(el, ctx) {
  const f = ctx.auditFilters;
  const [evData, expData] = await Promise.all([
    api(`/api/audit/events?${new URLSearchParams({ stream: f.stream, op: f.op, exported: f.exported, q: f.q, limit: "120", offset: String(f.offset) })}`),
    api("/api/audit/exports"),
  ]);

  el.innerHTML = `
    <div class="tabs">
      <button class="tab ${f.tab === "events" ? "active" : ""}" data-atab="events">Audit Event Stream (${fmtNum(evData.total)})</button>
      <button class="tab ${f.tab === "exports" ? "active" : ""}" data-atab="exports">WORM Export Batches &amp; Hash Chain (${expData.exports.length})</button>
    </div>
    <div id="audit-panel"></div>
  `;

  el.querySelectorAll("[data-atab]").forEach((b) => {
    b.onclick = () => { f.tab = b.dataset.atab; renderAudit(el, ctx); };
  });

  const panel = el.querySelector("#audit-panel");

  if (f.tab === "events") {
    panel.innerHTML = `
      <div class="card">
        <div class="card-head">
          <div class="toolbar" style="flex:1">
            <select class="sel" id="af-stream">
              <option value="">All streams (${evData.streams.length})</option>
              ${evData.streams.map((s) => `<option value="${esc(s.stream)}" ${f.stream === s.stream ? "selected" : ""}>${esc(s.stream)} (${fmtNum(s.cnt)})</option>`).join("")}
            </select>
            <select class="sel" id="af-op">
              <option value="">All ops</option>
              ${["insert", "update", "delete", "read"].map((o) => `<option value="${o}" ${f.op === o ? "selected" : ""}>${o}</option>`).join("")}
            </select>
            <select class="sel" id="af-exp">
              <option value="">Exported: any</option>
              <option value="true" ${f.exported === "true" ? "selected" : ""}>Exported</option>
              <option value="false" ${f.exported === "false" ? "selected" : ""}>Pending export</option>
            </select>
            <input class="inp" id="af-q" style="min-width:220px;flex:1;max-width:340px" placeholder="Search inside JSONB record…" value="${esc(f.q)}" />
            <button class="btn sm primary" id="af-go">Search</button>
          </div>
        </div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Seq</th><th>Recorded</th><th>Stream</th><th>Op</th><th>Record ID</th><th>TXID</th><th>WORM</th><th>Payload Preview</th></tr></thead>
            <tbody>
              ${evData.events.map((e, i) => `
                <tr class="clickable" data-ev-idx="${i}">
                  <td class="mono">#${e.seq}</td>
                  <td class="mono" style="font-size:11px;white-space:nowrap">${fmtTime(e.recorded_at)}</td>
                  <td><span class="pill violet">${esc(e.stream)}</span></td>
                  <td><span class="pill">${esc(e.op)}</span></td>
                  <td>${entityLink(e.record_id)}</td>
                  <td class="mono" style="font-size:10.8px;color:var(--muted)">${esc(e.txid)}</td>
                  <td>${e.exported ? `<span class="pill ok">exported</span>` : `<span class="pill warn">pending</span>`}</td>
                  <td class="mono trunc" style="max-width:340px;font-size:11px;color:var(--muted)">${esc(JSON.stringify(e.record))}</td>
                </tr>
                <tr class="hidden" id="audit-exp-${i}"><td colspan="8" style="background:var(--subtle)">${renderJsonPre(e.record)}</td></tr>
              `).join("") || `<tr><td colspan="8" class="empty-state">No audit events match filter.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
    panel.querySelectorAll("[data-ev-idx]").forEach((row) => {
      row.addEventListener("click", (ev) => {
        if (ev.target.closest(".entity-link")) return;
        panel.querySelector(`#audit-exp-${row.dataset.evIdx}`)?.classList.toggle("hidden");
      });
    });
    const apply = () => {
      f.stream = panel.querySelector("#af-stream").value;
      f.op = panel.querySelector("#af-op").value;
      f.exported = panel.querySelector("#af-exp").value;
      f.q = panel.querySelector("#af-q").value.trim();
      f.offset = 0;
      renderAudit(el, ctx);
    };
    panel.querySelector("#af-go").onclick = apply;
    panel.querySelector("#af-q").addEventListener("keydown", (ev) => { if (ev.key === "Enter") apply(); });
  } else {
    const head = expData.head_anchor;
    panel.innerHTML = `
      <div class="card" style="margin-bottom:12px">
        <div class="card-head">
          <div class="card-title">External WORM Anchor (<code>.conclave/audit/head.json</code>) &amp; Cryptographic Chain Verification</div>
          <button class="btn sm ok" id="verify-worm-btn">⛓ Verify Full SHA-256 Hash Chain Now</button>
        </div>
        <div class="card-body">
          ${head ? `
            <div class="mono" style="font-size:11.6px;display:flex;gap:16px;flex-wrap:wrap">
              <span>Head Batch: <b>#${head.batch_seq}</b></span>
              <span>Export ID: ${entityLink(head.export_id, "audit_export")}</span>
              <span>Hash: <code>${esc(head.bundle_hash)}</code></span>
              <span>Updated: ${fmtTime(head.updated_at)}</span>
            </div>
          ` : `<div class="empty-state">No external head.json anchor written yet.</div>`}
          <div id="worm-verify-result" style="margin-top:10px"></div>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><div class="card-title">Exported WORM Audit Batches (${expData.exports.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Batch</th><th>Export ID</th><th class="num">Records</th><th>Bundle SHA-256</th><th>Surveillance</th><th>Window End</th><th>Stream Counts</th></tr></thead>
            <tbody>
              ${expData.exports.map((b) => `
                <tr class="clickable" data-inspect-kind="audit_export" data-inspect-id="${esc(b.export_id)}">
                  <td class="mono">#${b.batch_seq}</td>
                  <td>${entityLink(b.export_id, "audit_export")}</td>
                  <td class="num">${fmtNum(b.record_count)}</td>
                  <td class="mono" style="font-size:10.8px">${esc((b.bundle_hash || "").slice(0, 28))}…</td>
                  <td>${b.surveillance_sent ? statusPill("sent") : `<span class="pill">not configured</span>`}</td>
                  <td class="mono" style="font-size:11px">${fmtTime(b.to_ts)}</td>
                  <td class="mono trunc" style="max-width:260px;font-size:10.8px;color:var(--muted)">${esc(JSON.stringify(b.counts || {}))}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
    panel.querySelector("#verify-worm-btn").onclick = async () => {
      const box = panel.querySelector("#worm-verify-result");
      box.innerHTML = `<div class="loading-state">Hashing every WORM batch on disk from genesis to head.json…</div>`;
      const res = await api("/api/audit/verify");
      box.innerHTML = res.verified
        ? `<div class="pill ok" style="padding:6px 12px;font-size:12px">✓ VERIFIED INTACT — All ${res.batch_count} WORM batches match SHA-256 hash chain from genesis through external head.json anchor (0 tampered, 0 missing).</div>`
        : `<div class="err-banner"><b>CHAIN INTEGRITY FAILURE:</b><ul>${res.errors.map((e) => `<li>${esc(e)}</li>`).join("")}</ul></div>`;
    };
  }
}

export async function renderAuditExportDetail(bodyEl, exportId) {
  bodyEl.innerHTML = `<div class="loading-state">Loading WORM audit bundle ${esc(exportId)}…</div>`;
  const d = await api(`/api/audit/exports/${encodeURIComponent(exportId)}?limit=200`);
  bodyEl.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Batch Seq</div><div class="kpi-val">#${d.export.batch_seq}</div></div>
      <div class="kpi"><div class="kpi-label">Records</div><div class="kpi-val">${fmtNum(d.total_lines)}</div></div>
      <div class="kpi"><div class="kpi-label">Bundle Hash Check</div><div style="margin-top:4px">${d.hash_verified ? `<span class="pill ok">✓ SHA-256 Verified</span>` : `<span class="pill err">✕ Hash Mismatch</span>`}</div></div>
    </div>
    <div class="card">
      <div class="card-head"><div class="card-title">Manifest &amp; Hashes</div></div>
      <div class="card-body">${renderJsonPre({ export: d.export, manifest: d.manifest })}</div>
    </div>
    <div class="card">
      <div class="card-head"><div class="card-title">Bundle Records (first ${d.records.length} of ${d.total_lines})</div></div>
      <div class="card-body flush tbl-wrap">
        <table class="tbl">
          <thead><tr><th>Seq</th><th>Stream</th><th>Op</th><th>Record ID</th><th>Record</th></tr></thead>
          <tbody>
            ${d.records.map((r) => `
              <tr>
                <td class="mono">#${r.seq}</td>
                <td><span class="pill">${esc(r.stream)}</span></td>
                <td>${esc(r.op)}</td>
                <td>${entityLink(r.record_id)}</td>
                <td class="mono" style="font-size:10.8px;word-break:break-word">${esc(JSON.stringify(r.record || r))}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

// ============================================================================
// 6. SECURITY, IFC LABELS, KMS BROKER, POLICIES & PLATFORM CONFIG
// ============================================================================
export async function renderSecurity(el, ctx) {
  const tab = ctx.secTab || "broker";
  const d = await api(`/api/security?decision=${encodeURIComponent(ctx.secDecision || "")}`);

  el.innerHTML = `
    <div class="tabs">
      <button class="tab ${tab === "broker" ? "active" : ""}" data-stab="broker">KMS Broker Log (${d.mints.length})</button>
      <button class="tab ${tab === "labels" ? "active" : ""}" data-stab="labels">IFC Labels &amp; Principals (${d.labels.length}/${d.principals.length})</button>
      <button class="tab ${tab === "approvals" ? "active" : ""}" data-stab="approvals">Approvals &amp; Policies (${d.approvals.length}/${d.approval_policies.length})</button>
      <button class="tab ${tab === "barriers" ? "active" : ""}" data-stab="barriers">Wall Crossings, Releases &amp; SCIM</button>
      <button class="tab ${tab === "config" ? "active" : ""}" data-stab="config">Platform Config, Connectors &amp; Agents</button>
    </div>
    <div id="sec-panel"></div>
  `;

  el.querySelectorAll("[data-stab]").forEach((b) => {
    b.onclick = () => { ctx.secTab = b.dataset.stab; renderSecurity(el, ctx); };
  });
  const panel = el.querySelector("#sec-panel");

  if (tab === "broker") {
    panel.innerHTML = `
      <div class="card">
        <div class="card-head">
          <div class="card-title">KMS Broker ES256 Task Token Mint Log</div>
          <div class="toolbar">
            <button class="btn sm ${!ctx.secDecision ? "active" : ""}" data-dec="">All</button>
            <button class="btn sm ${ctx.secDecision === "denied" ? "active" : ""}" data-dec="denied">Denied Only</button>
            <button class="btn sm ${ctx.secDecision === "allowed" ? "active" : ""}" data-dec="allowed">Allowed</button>
          </div>
        </div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Time</th><th>Task</th><th>Tool</th><th>Decision</th><th>Reason</th><th>Audience</th><th>JTI</th></tr></thead>
            <tbody>
              ${d.mints.map((m) => `
                <tr>
                  <td class="mono" style="font-size:11px;white-space:nowrap">${fmtTime(m.created_at)}</td>
                  <td>${entityLink(m.task_id, "task")}</td>
                  <td class="mono">${esc(m.tool)}</td>
                  <td>${statusPill(m.decision)}</td>
                  <td style="color:${m.reason ? "var(--err-ink)" : "var(--muted)"}">${esc(m.reason || "—")}</td>
                  <td class="mono" style="font-size:10.8px;color:var(--muted)">${esc(m.audience)}</td>
                  <td class="mono" style="font-size:10.5px;color:var(--muted)">${esc(m.jti.slice(0, 14))}…</td>
                </tr>
              `).join("") || `<tr><td colspan="7" class="empty-state">No token mint rows match filter.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
    panel.querySelectorAll("[data-dec]").forEach((b) => {
      b.onclick = () => { ctx.secDecision = b.dataset.dec; renderSecurity(el, ctx); };
    });
  } else if (tab === "labels") {
    panel.innerHTML = `
      <div class="grid-2">
        <div class="card">
          <div class="card-head"><div class="card-title">IFC Label Catalog (${d.labels.length})</div></div>
          <div class="card-body flush tbl-wrap">
            <table class="tbl">
              <thead><tr><th>ID</th><th>Policy Expression</th><th>all_of</th><th>any_of</th></tr></thead>
              <tbody>
                ${d.labels.map((l) => `
                  <tr>
                    <td class="mono"><b>L${l.label_id}</b></td>
                    <td><span class="pill cyan">${esc(l.display)}</span></td>
                    <td class="mono" style="font-size:11px">${(l.all_of || []).join(", ") || "—"}</td>
                    <td class="mono" style="font-size:11px">${(l.any_of || []).join(", ") || "—"}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
        <div class="card">
          <div class="card-head"><div class="card-title">Principals, Groups, Tier Roles &amp; Barriers (${d.principals.length})</div></div>
          <div class="card-body flush tbl-wrap">
            <table class="tbl">
              <thead><tr><th>Principal</th><th>Barrier</th><th>Groups</th><th>Tier Roles</th><th>Active</th></tr></thead>
              <tbody>
                ${d.principals.map((p) => `
                  <tr>
                    <td><b>${esc(p.principal_id)}</b><div style="font-size:11px;color:var(--muted)">${esc(p.display_name)}</div></td>
                    <td><span class="pill ${p.barrier === "private" ? "warn" : ""}">${esc(p.barrier)}</span></td>
                    <td>${(p.groups || []).map((g) => `<span class="pill">${esc(g)}</span>`).join(" ") || "—"}</td>
                    <td>${(p.roles || []).map((r) => `<span class="pill violet">${esc(r.role)}${r.scope_id ? `:${esc(r.scope_id)}` : ""}</span>`).join(" ") || (p.is_compliance ? `<span class="pill violet">compliance</span>` : "—")}</td>
                    <td>${statusPill(String(p.active))}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>
      <div class="card" style="margin-top:12px">
        <div class="card-head"><div class="card-title">Divisions &amp; ACG Groups</div></div>
        <div class="card-body">${renderJsonPre({ divisions: d.divisions, acg_groups: d.acg_groups })}</div>
      </div>
    `;
  } else if (tab === "approvals") {
    panel.innerHTML = `
      <div class="card" style="margin-bottom:12px">
        <div class="card-head"><div class="card-title">Multi-Stage Approvals (${d.approvals.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Created</th><th>Approval ID</th><th>Task</th><th>Tool</th><th>Approver</th><th>Stage</th><th>Status</th><th>Summary</th></tr></thead>
            <tbody>
              ${d.approvals.map((a) => `
                <tr>
                  <td class="mono" style="font-size:11px;white-space:nowrap">${fmtTime(a.created_at)}</td>
                  <td class="mono" style="font-size:11px">${esc(a.approval_id)}</td>
                  <td>${entityLink(a.task_id, "task")}</td>
                  <td class="mono">${esc(a.tool)}</td>
                  <td>${esc(a.approver)}</td>
                  <td class="mono">${a.current_stage}/${(a.stages || []).length || 1}</td>
                  <td>${statusPill(a.status)}</td>
                  <td class="mono trunc" style="max-width:260px;font-size:10.8px;color:var(--muted)">${esc(JSON.stringify(a.summary))}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><div class="card-title">Declarative Approval Policies (${d.approval_policies.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Name</th><th>Tier</th><th>Tool Pattern</th><th>Stages</th><th>Enabled</th><th>By</th></tr></thead>
            <tbody>
              ${d.approval_policies.slice(0, 60).map((p) => `
                <tr>
                  <td><b>${esc(p.name)}</b><div class="mono" style="font-size:10.5px;color:var(--muted)">${esc(p.policy_id)}</div></td>
                  <td><span class="pill violet">${esc(p.owner_tier)}</span></td>
                  <td class="mono">${esc(p.tool_pattern)}</td>
                  <td class="mono" style="font-size:11px">${(p.stages || []).map((s) => s.role).join(" → ")}</td>
                  <td>${statusPill(String(p.enabled))}</td>
                  <td>${esc(p.created_by)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  } else if (tab === "barriers") {
    panel.innerHTML = `
      <div class="grid-2">
        <div class="card">
          <div class="card-head"><div class="card-title">Wall Crossings (${d.wall_crossings.length})</div></div>
          <div class="card-body flush tbl-wrap">
            <table class="tbl">
              <thead><tr><th>Principal</th><th>Space</th><th>Status</th><th>Hours</th><th>Approver</th><th>Expires</th></tr></thead>
              <tbody>
                ${d.wall_crossings.map((w) => `
                  <tr>
                    <td><b>${esc(w.principal_id)}</b></td>
                    <td>${entityLink(w.space_id, "space")}</td>
                    <td>${statusPill(w.status)}</td>
                    <td class="mono">${w.duration_hours}h</td>
                    <td>${esc(w.approver || "—")}</td>
                    <td class="mono" style="font-size:11px">${fmtTime(w.expires_at)}</td>
                  </tr>
                `).join("") || `<tr><td colspan="6" class="empty-state">No wall crossings.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
        <div class="card">
          <div class="card-head"><div class="card-title">Declassification / Release Requests (${d.release_requests.length})</div></div>
          <div class="card-body flush tbl-wrap">
            <table class="tbl">
              <thead><tr><th>Requester</th><th>Source → Target</th><th>Status</th><th>Approver</th><th>Created</th></tr></thead>
              <tbody>
                ${d.release_requests.map((r) => `
                  <tr>
                    <td>${esc(r.requested_by)}</td>
                    <td class="mono" style="font-size:10.8px">${esc(r.source_space_id)} → ${esc(r.target_space_id)}</td>
                    <td>${statusPill(r.status)}</td>
                    <td>${esc(r.approver || "—")}</td>
                    <td class="mono" style="font-size:11px">${fmtTime(r.created_at)}</td>
                  </tr>
                `).join("") || `<tr><td colspan="5" class="empty-state">No release requests.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      </div>
      <div class="card" style="margin-top:12px">
        <div class="card-head"><div class="card-title">SCIM &amp; Entitlement Events (${d.entitlement_events.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>ID</th><th>Received</th><th>Principal</th><th>Group</th><th>Op</th></tr></thead>
            <tbody>
              ${d.entitlement_events.map((e) => `
                <tr>
                  <td class="mono">#${e.id}</td>
                  <td class="mono" style="font-size:11px">${fmtTime(e.received_at)}</td>
                  <td><b>${esc(e.principal_id)}</b></td>
                  <td><span class="pill">${esc(e.group_id)}</span></td>
                  <td>${statusPill(e.op)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  } else if (tab === "config") {
    panel.innerHTML = `
      <div class="card" style="margin-bottom:12px">
        <div class="card-head"><div class="card-title">Connectors &amp; Encrypted Provider Secrets Metadata</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Server ID</th><th>Display Name</th><th>Enabled</th><th>Rollout</th><th>Timeout</th><th>Updated By</th></tr></thead>
            <tbody>
              ${d.connectors.map((c) => `
                <tr>
                  <td class="mono"><b>${esc(c.server_id)}</b></td>
                  <td>${esc(c.display_name)}</td>
                  <td>${statusPill(String(c.enabled))}</td>
                  <td><span class="pill">${esc(c.rollout_scope)}</span></td>
                  <td class="mono">${c.timeout_seconds}s</td>
                  <td>${esc(c.updated_by)} · ${fmtRelTime(c.updated_at)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
      ${d.provider_secrets.length ? `
        <div class="card" style="margin-bottom:12px">
          <div class="card-head"><div class="card-title">Configured Provider Secrets (Write-Only Metadata — Ciphertext Masked)</div></div>
          <div class="card-body">${renderJsonPre(d.provider_secrets)}</div>
        </div>
      ` : ""}
      <div class="card" style="margin-bottom:12px">
        <div class="card-head"><div class="card-title">Platform Config Version History (${d.platform_configs.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Ver</th><th>Provider</th><th>Lead Model</th><th>Frozen</th><th>Disabled Servers/Tools</th><th>By / Reason</th><th>Created</th></tr></thead>
            <tbody>
              ${d.platform_configs.map((c) => `
                <tr>
                  <td class="mono">v${c.version}</td>
                  <td><span class="pill accent">${esc(c.model_provider || "env")}</span></td>
                  <td class="mono" style="font-size:11px">${esc(c.lead_model)}</td>
                  <td>${c.actions_frozen ? `<span class="pill err">FROZEN</span>` : `<span class="pill ok">active</span>`}</td>
                  <td class="mono" style="font-size:10.8px">${[...(c.disabled_servers || []), ...(c.disabled_tools || [])].join(", ") || "—"}</td>
                  <td>${esc(c.changed_by)} — <span style="color:var(--muted)">${esc(c.reason)}</span></td>
                  <td class="mono" style="font-size:11px">${fmtTime(c.created_at)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><div class="card-title">Registered Agent Definitions (${d.agent_definitions.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Role</th><th>Ver</th><th>Model</th><th>Tools</th><th>Description</th></tr></thead>
            <tbody>
              ${d.agent_definitions.map((a) => `
                <tr>
                  <td><span class="pill violet">${esc(a.role)}</span></td>
                  <td class="mono">v${a.version}</td>
                  <td class="mono" style="font-size:11px">${esc(a.model)}</td>
                  <td class="mono" style="font-size:10.5px;max-width:300px;word-break:break-word">${(a.tools || []).join(", ")}</td>
                  <td style="font-size:11.5px;color:var(--muted)">${esc(a.description)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }
}

// ============================================================================
// 7. SANDBOX SESSIONS & ISOLATED SANDBOXES (SHOWN SEPARATELY)
// ============================================================================
export async function renderSandboxes(el, ctx) {
  const data = await api("/api/sandboxes?limit=120");
  const sessions = data.sessions || [];
  const sandboxes = data.sandboxes || [];
  const tab = ctx?.sbxTab || "sessions";
  const openSessions = sessions.filter((s) => !["closing", "closed", "failed"].includes(s.state)).length;
  const pausedSessions = sessions.filter((s) => s.state === "stopped").length;
  const activeBoxes = sandboxes.filter((b) => b.status === "active").length;
  const warmBoxes = sandboxes.filter((b) => b.status === "ready").length;

  el.innerHTML = `
    <div class="kpi-grid" style="margin-bottom:12px">
      <div class="kpi"><div class="kpi-label">Open Sessions</div><div class="kpi-val">${openSessions}</div><div class="kpi-sub">${pausedSessions} paused with files · ${sessions.length} total</div></div>
      <div class="kpi"><div class="kpi-label">Active Sandboxes</div><div class="kpi-val">${activeBoxes}</div><div class="kpi-sub">${warmBoxes} clean in warm pool · ${sandboxes.length} total</div></div>
    </div>
    <div class="tabs">
      <button class="tab ${tab === "sessions" ? "active" : ""}" data-sbxtab="sessions">Python Sessions (${sessions.length})</button>
      <button class="tab ${tab === "sandboxes" ? "active" : ""}" data-sbxtab="sandboxes">Sandboxes / Containers (${sandboxes.length})</button>
    </div>
    <div id="sbx-panel"></div>
  `;

  el.querySelectorAll("[data-sbxtab]").forEach((b) => {
    b.onclick = () => {
      if (ctx) ctx.sbxTab = b.dataset.sbxtab;
      renderSandboxes(el, ctx);
    };
  });

  const panel = el.querySelector("#sbx-panel");
  const savePill = (state, unsaved) => {
    const st = state || "none";
    const cls = st === "saved" ? "ok" : st === "partial" ? "warn" : st === "failed" ? "err" : "";
    const extra = (unsaved || []).length ? ` · ${unsaved.length} unsaved` : "";
    return `<span class="pill ${cls}">${esc(st)}${extra}</span>`;
  };
  if (tab === "sessions") {
    panel.innerHTML = `
      <div class="card">
        <div class="card-head">
          <div class="card-title">Conversation Python Sessions (${sessions.length}) — Click a session to inspect inputs, cells, incremental saves &amp; leases</div>
        </div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Session ID</th><th>Scope</th><th>Space / Ep</th><th>State</th><th>Current Sandbox</th><th>Started By</th><th class="num">Cells / Vars</th><th>Durable Save</th><th>Labels</th><th>Last Used</th></tr></thead>
            <tbody>
              ${sessions.map((s) => `
                <tr class="clickable" data-inspect-kind="sandbox_session" data-inspect-id="${esc(s.session_id)}">
                  <td class="mono">${esc(s.session_id)} ${s.background ? `<span class="pill" style="font-size:9.8px">bg</span>` : ""}</td>
                  <td class="mono trunc" style="max-width:210px;font-size:11px" title="${esc(s.scope_key)}">${esc(s.scope_key)}</td>
                  <td>${entityLink(s.space_id, "space")} · e${s.epoch}</td>
                  <td>${statusPill(s.state)}</td>
                  <td>${s.sandbox_id ? entityLink(s.sandbox_id, "sandbox") : `<span style="color:var(--muted)">—</span>`}</td>
                  <td>${esc(s.started_by)}</td>
                  <td class="num mono">${s.cells || 0} / ${(s.variables || []).length}</td>
                  <td class="mono" style="font-size:11px">${savePill(s.save_state, s.unsaved_files)} ${s.snapshot_bytes ? `<span style="color:var(--muted)">${fmtBytes(s.snapshot_bytes)} (${s.snapshot_files || 0}f · #${s.save_seq || 0})</span>` : ""}</td>
                  <td class="mono" style="font-size:11px">${(s.label_ids || []).map((l) => `L${l}`).join(", ") || "—"}</td>
                  <td class="mono" style="font-size:11px">${fmtRelTime(s.last_used_at)}</td>
                </tr>
              `).join("") || `<tr><td colspan="10" class="empty-state">No sessions recorded.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
  } else {
    panel.innerHTML = `
      <div class="card">
        <div class="card-head">
          <div class="card-title">Isolated Sandboxes (${sandboxes.length}) — Click any row to browse workspace files &amp; events</div>
        </div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Sandbox ID</th><th>Session</th><th>Space / Ep</th><th>Backend / Template</th><th>Status</th><th class="num">Events</th><th>Labels</th><th>Last Used</th></tr></thead>
            <tbody>
              ${sandboxes.map((s) => `
                <tr class="clickable" data-inspect-kind="sandbox" data-inspect-id="${esc(s.sandbox_id)}">
                  <td class="mono">${esc(s.sandbox_id)} ${s.has_workspace_dir ? `<span class="pill cyan" style="font-size:9.8px">files</span>` : ""}</td>
                  <td>${s.session_id ? entityLink(s.session_id, "sandbox_session") : (s.status === "ready" ? `<span class="pill cyan">warm pool</span>` : `<span style="color:var(--muted)">—</span>`)}</td>
                  <td>${s.space_id ? `${entityLink(s.space_id, "space")} · e${s.epoch}` : `<span style="color:var(--muted)">clean</span>`}</td>
                  <td><span class="pill">${esc(s.backend)}</span> <span style="color:var(--muted)">${esc(s.template)}</span></td>
                  <td>${statusPill(s.status)}</td>
                  <td class="num">${s.event_count}</td>
                  <td class="mono" style="font-size:11px">${(s.label_ids || []).map((l) => `L${l}`).join(", ") || "—"}</td>
                  <td class="mono" style="font-size:11px">${fmtRelTime(s.last_used_at)}</td>
                </tr>
              `).join("") || `<tr><td colspan="8" class="empty-state">No sandboxes recorded.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }
}

export async function renderSandboxSessionDetail(bodyEl, sessionId) {
  bodyEl.innerHTML = `<div class="loading-state">Loading session ${esc(sessionId)}…</div>`;
  const d = await api(`/api/sandbox-sessions/${encodeURIComponent(sessionId)}`);
  const s = d.session;
  const bs = d.blob_stats || {};
  const saveCls = s.save_state === "saved" ? "ok" : s.save_state === "partial" ? "warn" : s.save_state === "failed" ? "err" : "";
  bodyEl.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">State</div><div style="margin-top:4px">${statusPill(s.state)} ${s.background ? `<span class="pill">background</span>` : `<span class="pill accent">chat</span>`}</div></div>
      <div class="kpi"><div class="kpi-label">Durable Save</div><div style="margin-top:4px"><span class="pill ${saveCls}">${esc(s.save_state || "none")}</span> <span class="mono" style="font-size:11px">seq #${s.save_seq || 0}</span></div><div class="kpi-sub">${s.snapshot_at ? `saved ${fmtRelTime(s.snapshot_at)}` : "no saves yet"} · ${bs.uploaded_blobs || 0} blobs</div></div>
      <div class="kpi"><div class="kpi-label">Current Sandbox</div><div style="margin-top:4px">${s.sandbox_id ? entityLink(s.sandbox_id, "sandbox") : `<span style="color:var(--muted)">none (${esc(s.state)})</span>`}</div><div class="kpi-sub">${entityLink(s.space_id, "space")} · ep ${s.epoch}</div></div>
      <div class="kpi"><div class="kpi-label">Cells / Variables</div><div class="kpi-val" style="font-size:17px">${s.cells || 0} / ${(s.variables || []).length}</div></div>
    </div>

    ${s.save_error || (s.unsaved_files || []).length ? `
      <div class="${s.save_state === "failed" ? "err-banner" : "card"}" style="margin-bottom:12px${s.save_state !== "failed" ? ";border-color:var(--warn-ink)" : ""}">
        <div style="${s.save_state !== "failed" ? "padding:10px 12px" : ""}">
          <b>Save status (${esc(s.save_state || "unknown")}):</b> ${esc(s.save_error || "some files could not be saved")}
          ${(s.unsaved_files || []).length ? `<div class="mono" style="margin-top:4px;font-size:11px">Unsaved files (${s.unsaved_files.length}): ${(s.unsaved_files || []).map((f) => esc(f)).join(", ")}</div>` : ""}
        </div>
      </div>
    ` : ""}

    <div class="card" style="margin-bottom:12px">
      <div class="card-head"><div class="card-title">Session Metadata</div></div>
      <div class="card-body">
        <div class="mono" style="font-size:11.5px;display:flex;flex-wrap:wrap;gap:14px">
          <span>Scope: <b>${esc(s.scope_key)}</b></span>
          <span>Started by: <b>${esc(s.started_by)}</b></span>
          <span>Labels: <b>${(s.label_ids || []).map((l) => `L${l}`).join(", ") || "none"}</b></span>
          <span>Saved workspace: <b>${s.snapshot_bytes ? `${fmtBytes(s.snapshot_bytes)} (${s.snapshot_files || 0} files, ${bs.uploaded_blobs || 0} blobs)` : "none"}</b></span>
          ${s.close_reason ? `<span>Closed: <b>${esc(s.close_reason)}</b></span>` : ""}
        </div>
        ${(s.variables || []).length ? `<div style="margin-top:8px"><span style="font-size:11px;color:var(--muted)">In-memory variables:</span> ${(s.variables || []).map((v) => `<span class="pill" style="margin:2px">${esc(v)}</span>`).join("")}</div>` : ""}
      </div>
    </div>

    <div class="grid-2" style="margin-bottom:12px">
      <div class="card">
        <div class="card-head"><div class="card-title">Loaded Inputs (${d.inputs.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Artifact</th><th>Path</th><th>Labels</th></tr></thead>
            <tbody>
              ${d.inputs.map((i) => `
                <tr>
                  <td class="mono" style="font-size:11px">${esc(i.artifact_id)}</td>
                  <td class="mono" style="font-size:11px">${esc(i.path || i.name)}</td>
                  <td class="mono" style="font-size:11px">${(i.label_ids || []).map((l) => `L${l}`).join(", ") || "—"}</td>
                </tr>
              `).join("") || `<tr><td colspan="3" class="empty-state">No inputs loaded.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><div class="card-title">Task Trees (${d.tasks.length}) &amp; Leases (${d.leases.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Root Task</th><th>Labels Synced</th><th>Inputs Synced</th></tr></thead>
            <tbody>
              ${d.tasks.map((t) => `
                <tr>
                  <td>${entityLink(t.root_task_id, "task")}</td>
                  <td class="mono" style="font-size:11px">${(t.label_ids || []).map((l) => `L${l}`).join(", ") || "—"}</td>
                  <td class="mono" style="font-size:11px">${(t.inputs || []).length}</td>
                </tr>
              `).join("") || `<tr><td colspan="3" class="empty-state">No synced task trees.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="card" style="margin-bottom:12px">
      <div class="card-head"><div class="card-title">Python Cells in Memory (${d.cells.length})</div></div>
      <div class="card-body flush tbl-wrap">
        <table class="tbl">
          <thead><tr><th>Time</th><th>Cell Ref</th><th>Task</th><th>Code</th></tr></thead>
          <tbody>
            ${d.cells.map((c) => `
              <tr>
                <td class="mono" style="font-size:11px;white-space:nowrap">${fmtTime(c.at)}</td>
                <td class="mono" style="font-size:11px">${esc(c.cell_ref)}</td>
                <td>${entityLink(c.task_id, "task")}</td>
                <td class="mono" style="font-size:10.8px;white-space:pre-wrap;max-width:460px">${esc((c.code || "").slice(0, 300))}</td>
              </tr>
            `).join("") || `<tr><td colspan="4" class="empty-state">No Python cells currently in memory.</td></tr>`}
          </tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Session Events (${d.events.length})</div></div>
      <div class="card-body flush tbl-wrap">
        <table class="tbl">
          <thead><tr><th>Time</th><th>Tool</th><th>Sandbox</th><th>Task</th><th>Detail</th></tr></thead>
          <tbody>
            ${d.events.map((e) => `
              <tr>
                <td class="mono" style="font-size:11px;white-space:nowrap">${fmtTime(e.at)}</td>
                <td class="mono"><b>${esc(e.tool)}</b></td>
                <td>${e.sandbox_id ? entityLink(e.sandbox_id, "sandbox") : "—"}</td>
                <td>${entityLink(e.task_id, "task")}</td>
                <td class="mono" style="font-size:10.8px;word-break:break-word">${esc(JSON.stringify(e.detail))}</td>
              </tr>
            `).join("") || `<tr><td colspan="5" class="empty-state">No events recorded.</td></tr>`}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

export async function renderSandboxDetail(bodyEl, sandboxId) {
  bodyEl.innerHTML = `<div class="loading-state">Loading sandbox ${esc(sandboxId)}…</div>`;
  const d = await api(`/api/sandboxes/${encodeURIComponent(sandboxId)}`);
  const s = d.sandbox;
  const sess = d.session;
  bodyEl.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Status</div><div style="margin-top:4px">${statusPill(s.status)} <span class="pill">${esc(s.backend)}</span></div></div>
      <div class="kpi"><div class="kpi-label">Owning Session</div><div style="margin-top:4px">${sess ? entityLink(sess.session_id, "sandbox_session") : (s.root_task_id ? entityLink(s.root_task_id, "task") : `<span style="color:var(--muted)">clean warm pool</span>`)}</div></div>
      <div class="kpi"><div class="kpi-label">Space / Epoch</div><div style="margin-top:4px">${s.space_id ? `${entityLink(s.space_id, "space")} · ep ${s.epoch}` : `<span style="color:var(--muted)">unassigned</span>`}</div></div>
      <div class="kpi"><div class="kpi-label">Events / Files</div><div class="kpi-val" style="font-size:17px">${d.events.length} / ${d.files.length}</div></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Execution Timeline (${d.events.length})</div></div>
      <div class="card-body flush tbl-wrap">
        <table class="tbl">
          <thead><tr><th>Time</th><th>Tool</th><th>Task</th><th>Detail</th></tr></thead>
          <tbody>
            ${d.events.map((e) => `
              <tr>
                <td class="mono" style="font-size:11px;white-space:nowrap">${fmtTime(e.at)}</td>
                <td class="mono"><b>${esc(e.tool)}</b></td>
                <td>${entityLink(e.task_id, "task")}</td>
                <td class="mono" style="font-size:10.8px;word-break:break-word">${esc(JSON.stringify(e.detail))}</td>
              </tr>
            `).join("") || `<tr><td colspan="4" class="empty-state">No sandbox events.</td></tr>`}
          </tbody>
        </table>
      </div>
    </div>

    <div class="split-pane">
      <div class="card">
        <div class="card-head"><div class="card-title">Workspace Files &amp; Python Cells (${d.files.length})</div></div>
        <div class="card-body flush" style="max-height:420px;overflow-y:auto">
          ${d.files.map((f) => `
            <div class="omni-item" data-sbx-file="${esc(f.rel_path)}" style="border-radius:0;border-bottom:1px solid var(--border)">
              <span class="mono" style="font-size:11.2px;overflow:hidden;text-overflow:ellipsis">${f.is_cell ? "🐍 " : "📄 "}${esc(f.rel_path)}</span>
              <span class="mono" style="font-size:10.5px;color:var(--muted);flex:none">${fmtBytes(f.size_bytes)}</span>
            </div>
          `).join("") || `<div class="empty-state">Workspace directory cleaned up or empty.</div>`}
        </div>
      </div>
      <div class="card">
        <div class="card-head"><div class="card-title" id="sbx-file-title">File / Cell Preview</div></div>
        <div class="card-body" id="sbx-file-body"><div class="empty-state">Select a file or Python cell on the left to inspect its source.</div></div>
      </div>
    </div>
  `;

  bodyEl.querySelectorAll("[data-sbx-file]").forEach((row) => {
    row.addEventListener("click", async () => {
      const p = row.dataset.sbxFile;
      const titleEl = bodyEl.querySelector("#sbx-file-title");
      const contentEl = bodyEl.querySelector("#sbx-file-body");
      titleEl.textContent = p;
      contentEl.innerHTML = `<div class="loading-state">Reading ${esc(p)}…</div>`;
      try {
        const res = await api(`/api/sandboxes/${encodeURIComponent(sandboxId)}/file?path=${encodeURIComponent(p)}`);
        contentEl.innerHTML = `<pre class="code" style="max-height:460px">${esc(res.content)}</pre>${res.truncated ? `<div style="font-size:11px;color:var(--warn-ink);margin-top:4px">Truncated to 120 KB (total ${fmtBytes(res.size_bytes)})</div>` : ""}`;
      } catch (err) {
        contentEl.innerHTML = `<div class="err-banner">${esc(err.message)}</div>`;
      }
    });
  });
}

// ============================================================================
// 8. TEMPORAL WORKFLOWS, DURABLE QUEUES, OUTBOX, PLAYBOOKS & BRIDGES
// ============================================================================
export async function renderWorkflows(el, ctx) {
  const tab = ctx.wfTab || "temporal";
  const d = await api("/api/workflows?limit=60");
  const tm = d.temporal_metrics?.metrics || {};

  el.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Temporal Workflows</div><div class="kpi-val">${d.temporal?.workflows?.length || 0}</div><div class="kpi-sub">${d.temporal?.ok ? "Live on :7233" : esc(d.temporal?.error || "unavailable")}</div></div>
      <div class="kpi"><div class="kpi-label">Active Harness Leases</div><div class="kpi-val">${d.durable.leases.length}</div><div class="kpi-sub">${d.durable.parked_calls.length} parked · ${d.durable.steers.length} steers</div></div>
      <div class="kpi"><div class="kpi-label">Actions Outbox / Mailbox</div><div class="kpi-val">${d.outbox.length} / ${d.mailbox.length}</div><div class="kpi-sub">Outbound deliveries</div></div>
      <div class="kpi"><div class="kpi-label">Temporal Goroutines / Mem</div><div class="kpi-val" style="font-size:17px">${tm.go_goroutines || "—"}</div><div class="kpi-sub">${tm.go_memstats_alloc_bytes ? fmtBytes(tm.go_memstats_alloc_bytes) : "metrics unavailable"}</div></div>
    </div>

    <div class="tabs">
      <button class="tab ${tab === "temporal" ? "active" : ""}" data-wtab="temporal">Temporal Workflows (${d.temporal?.workflows?.length || 0})</button>
      <button class="tab ${tab === "durable" ? "active" : ""}" data-wtab="durable">Durable Agent State</button>
      <button class="tab ${tab === "outbox" ? "active" : ""}" data-wtab="outbox">Outbox &amp; Mailbox (${d.outbox.length}/${d.mailbox.length})</button>
      <button class="tab ${tab === "playbooks" ? "active" : ""}" data-wtab="playbooks">Playbooks (${d.playbooks.length}/${d.playbook_runs.length})</button>
      <button class="tab ${tab === "bridges" ? "active" : ""}" data-wtab="bridges">Teams / Slack Bridges (${d.channel_bindings.length}/${d.channel_deliveries.length})</button>
    </div>
    <div id="wf-panel"></div>
  `;

  el.querySelectorAll("[data-wtab]").forEach((b) => {
    b.onclick = () => { ctx.wfTab = b.dataset.wtab; renderWorkflows(el, ctx); };
  });
  const panel = el.querySelector("#wf-panel");

  if (tab === "temporal") {
    panel.innerHTML = `
      <div class="card">
        <div class="card-head"><div class="card-title">Temporal Workflow Executions — Click any row for full Temporal event history</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Workflow ID</th><th>Type</th><th>Status</th><th>Linked Task</th><th>Queue</th><th>Started</th><th>Closed</th></tr></thead>
            <tbody>
              ${(d.temporal?.workflows || []).map((w) => `
                <tr class="clickable" data-inspect-kind="workflow" data-inspect-id="${esc(w.workflow_id)}">
                  <td class="mono">${esc(w.workflow_id)}</td>
                  <td><span class="pill violet">${esc(w.type)}</span></td>
                  <td>${statusPill(w.status)}</td>
                  <td>${w.task_id ? entityLink(w.task_id, "task") : "—"}</td>
                  <td class="mono" style="font-size:11px">${esc(w.task_queue || "—")}</td>
                  <td class="mono" style="font-size:11px">${fmtTime(w.start_time)}</td>
                  <td class="mono" style="font-size:11px">${fmtTime(w.close_time)}</td>
                </tr>
              `).join("") || `<tr><td colspan="7" class="empty-state">${esc(d.temporal?.error || "No Temporal workflows.")}</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
      ${Object.keys(tm).length ? `
        <div class="card" style="margin-top:12px">
          <div class="card-head"><div class="card-title">Temporal Prometheus Metrics (${esc(d.temporal_metrics.url || "")})</div></div>
          <div class="card-body">${renderJsonPre(tm)}</div>
        </div>
      ` : ""}
    `;
  } else if (tab === "durable") {
    panel.innerHTML = `
      <div class="grid-2" style="margin-bottom:12px">
        <div class="card">
          <div class="card-head"><div class="card-title">Active Harness Leases (${d.durable.leases.length})</div></div>
          <div class="card-body">${d.durable.leases.length ? renderJsonPre(d.durable.leases) : `<div class="empty-state">No active harness leases.</div>`}</div>
        </div>
        <div class="card">
          <div class="card-head"><div class="card-title">Parked Approval Calls (${d.durable.parked_calls.length}) &amp; Steers (${d.durable.steers.length})</div></div>
          <div class="card-body">${(d.durable.parked_calls.length || d.durable.steers.length) ? renderJsonPre({ parked_calls: d.durable.parked_calls, steers: d.durable.steers }) : `<div class="empty-state">No parked calls or steers.</div>`}</div>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><div class="card-title">Most Recent Tool Steps Across All Agents (${d.durable.recent_steps.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Updated</th><th>Root Task</th><th>Role</th><th>Tool</th><th>Status</th><th class="num">Dur</th></tr></thead>
            <tbody>
              ${d.durable.recent_steps.map((s) => `
                <tr>
                  <td class="mono" style="font-size:11px">${fmtTime(s.updated_at)}</td>
                  <td>${entityLink(s.root_task_id, "task")}</td>
                  <td><span class="pill violet">${esc(s.role)}</span></td>
                  <td class="mono">${esc(s.tool)}</td>
                  <td>${statusPill(s.status)}</td>
                  <td class="num">${s.duration_secs}s</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  } else if (tab === "outbox") {
    panel.innerHTML = `
      <div class="card" style="margin-bottom:12px">
        <div class="card-head"><div class="card-title">Actions Outbox (conclave_actions.outbox)</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Created</th><th>Outbox ID</th><th>Kind</th><th>Status</th><th>Task</th><th>Requester</th><th>Error</th></tr></thead>
            <tbody>
              ${d.outbox.map((o) => `
                <tr>
                  <td class="mono" style="font-size:11px">${fmtTime(o.created_at)}</td>
                  <td class="mono" style="font-size:11px">${esc(o.outbox_id)}</td>
                  <td><span class="pill">${esc(o.kind)}</span></td>
                  <td>${statusPill(o.status)}</td>
                  <td>${entityLink(o.task_id, "task")}</td>
                  <td>${esc(o.requested_by)}</td>
                  <td style="color:var(--err-ink)">${esc(o.error || "—")}</td>
                </tr>
              `).join("") || `<tr><td colspan="7" class="empty-state">Outbox is empty.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><div class="card-title">Local Delivered Mailbox (<code>.conclave/mailbox.jsonl</code> — latest ${d.mailbox.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Outbox ID</th><th>To</th><th>Subject</th><th>Body Preview</th></tr></thead>
            <tbody>
              ${d.mailbox.map((m) => `
                <tr>
                  <td class="mono" style="font-size:11px">${esc(m.outbox_id || "—")}</td>
                  <td>${(m.to || []).map((r) => `<span class="pill">${esc(r)}</span>`).join(" ")}</td>
                  <td>${esc(m.subject || "—")}</td>
                  <td class="trunc" style="max-width:420px;color:var(--muted)">${esc((m.body || "").slice(0, 220))}</td>
                </tr>
              `).join("") || `<tr><td colspan="4" class="empty-state">Mailbox is empty.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
  } else if (tab === "playbooks") {
    panel.innerHTML = `
      <div class="card" style="margin-bottom:12px">
        <div class="card-head"><div class="card-title">Playbook Runs (${d.playbook_runs.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Started</th><th>Slug</th><th>Trigger</th><th>Space</th><th>Task</th><th>Status</th><th>Material Δ</th></tr></thead>
            <tbody>
              ${d.playbook_runs.map((r) => `
                <tr>
                  <td class="mono" style="font-size:11px">${fmtTime(r.started_at)}</td>
                  <td class="mono">${esc(r.playbook_slug)}</td>
                  <td><span class="pill">${esc(r.trigger_kind)}</span></td>
                  <td>${entityLink(r.space_id, "space")}</td>
                  <td>${entityLink(r.task_id, "task")}</td>
                  <td>${statusPill(r.status)}</td>
                  <td>${r.material_change ? `<span class="pill warn">material Δ</span>` : "—"}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  } else if (tab === "bridges") {
    panel.innerHTML = `
      <div class="card" style="margin-bottom:12px">
        <div class="card-head"><div class="card-title">Channel Bindings (${d.channel_bindings.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Binding</th><th>Provider</th><th>Channel</th><th>Space</th><th>Enabled</th><th>Created By</th></tr></thead>
            <tbody>
              ${d.channel_bindings.map((b) => `
                <tr>
                  <td class="mono" style="font-size:11px">${esc(b.binding_id)}</td>
                  <td><span class="pill cyan">${esc(b.provider)}</span></td>
                  <td>${esc(b.external_channel_name || b.external_channel_id)}</td>
                  <td>${entityLink(b.space_id, "space")}</td>
                  <td>${statusPill(String(b.enabled))}</td>
                  <td>${esc(b.created_by)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><div class="card-title">Channel Deliveries (${d.channel_deliveries.length})</div></div>
        <div class="card-body flush tbl-wrap">
          <table class="tbl">
            <thead><tr><th>Created</th><th>Provider</th><th>Kind</th><th>Space</th><th>Status</th><th>Error</th></tr></thead>
            <tbody>
              ${d.channel_deliveries.map((cd) => `
                <tr>
                  <td class="mono" style="font-size:11px">${fmtTime(cd.created_at)}</td>
                  <td><span class="pill">${esc(cd.provider)}</span></td>
                  <td>${esc(cd.kind)}</td>
                  <td>${entityLink(cd.space_id, "space")}</td>
                  <td>${statusPill(cd.status)}</td>
                  <td style="color:var(--err-ink)">${esc(cd.error || "—")}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }
}

export async function renderWorkflowDetail(bodyEl, wfId) {
  bodyEl.innerHTML = `<div class="loading-state">Querying Temporal for ${esc(wfId)}…</div>`;
  const d = await api(`/api/workflows/temporal/${encodeURIComponent(wfId)}`);
  if (!d.ok) {
    bodyEl.innerHTML = `<div class="err-banner">${esc(d.error || "Workflow not found in Temporal.")}</div>`;
    return;
  }
  const linkedTask = wfId.startsWith("conclave-task-") ? wfId.slice("conclave-task-".length) : null;
  bodyEl.innerHTML = `
    ${linkedTask ? `<div style="margin-bottom:4px">Linked Conclave Task: ${entityLink(linkedTask, "task")}</div>` : ""}
    <div class="card">
      <div class="card-head"><div class="card-title">Temporal Event History (${d.events.length} events shown)</div></div>
      <div class="card-body flush tbl-wrap">
        <table class="tbl">
          <thead><tr><th>#</th><th>Time</th><th>Event Type</th><th>Details</th></tr></thead>
          <tbody>
            ${d.events.map((ev) => `
              <tr>
                <td class="mono">${ev.event_id}</td>
                <td class="mono" style="font-size:11px;white-space:nowrap">${fmtTime(ev.time)}</td>
                <td><span class="pill accent">${esc(ev.type)}</span></td>
                <td class="mono" style="font-size:10.8px;word-break:break-word">${esc(JSON.stringify(ev.detail).slice(0, 320))}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>
    <details class="card">
      <summary class="card-head" style="cursor:pointer"><div class="card-title">Raw Temporal Describe Payload</div></summary>
      <div class="card-body">${renderJsonPre(d.describe)}</div>
    </details>
  `;
}

// ============================================================================
// 9. SPACES, EPOCHS, ARTIFACTS & DATA STORES
// ============================================================================
export async function renderSpaces(el, ctx) {
  const f = ctx.spaceFilters;
  const d = await api(`/api/spaces?kind=${encodeURIComponent(f.kind)}&q=${encodeURIComponent(f.q)}&limit=120`);
  el.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Spaces Shown</div><div class="kpi-val">${d.spaces.length}</div></div>
      <div class="kpi"><div class="kpi-label">Warehouse Records</div><div class="kpi-val">${fmtNum(d.data_stores.store1_records)}</div><div class="kpi-sub">conclave_store1</div></div>
      <div class="kpi"><div class="kpi-label">Docs / Vector Chunks</div><div class="kpi-val">${fmtNum(d.data_stores.docs_documents)} / ${fmtNum(d.data_stores.docs_chunks)}</div><div class="kpi-sub">conclave_docs</div></div>
      <div class="kpi"><div class="kpi-label">Registered Skills</div><div class="kpi-val">${d.skills.length}</div></div>
    </div>

    <div class="card">
      <div class="card-head">
        <div class="toolbar" style="flex:1">
          <input class="inp" id="spf-q" style="min-width:220px;flex:1;max-width:340px" placeholder="Search space_id, name, creator…" value="${esc(f.q)}" />
          <select class="sel" id="spf-kind">
            <option value="">All kinds</option>
            ${["personal", "private", "division"].map((k) => `<option value="${k}" ${f.kind === k ? "selected" : ""}>${k}</option>`).join("")}
          </select>
          <button class="btn sm primary" id="spf-go">Filter</button>
        </div>
      </div>
      <div class="card-body flush tbl-wrap">
        <table class="tbl">
          <thead><tr><th>Space ID</th><th>Kind</th><th>Name</th><th class="num">Epoch</th><th class="num">Members</th><th class="num">Msgs</th><th class="num">Tasks</th><th class="num">Artifacts</th><th>Created</th></tr></thead>
          <tbody>
            ${d.spaces.map((s) => `
              <tr class="clickable" data-inspect-kind="space" data-inspect-id="${esc(s.space_id)}">
                <td class="mono">${esc(s.space_id)}</td>
                <td><span class="pill ${s.kind === "division" ? "violet" : (s.kind === "private" ? "cyan" : "")}">${esc(s.kind)}</span></td>
                <td><b>${esc(s.name)}</b></td>
                <td class="num">${s.current_epoch}</td>
                <td class="num">${s.member_count}</td>
                <td class="num">${s.message_count}</td>
                <td class="num">${s.task_count}</td>
                <td class="num">${s.artifact_count}</td>
                <td class="mono" style="font-size:11px">${fmtRelTime(s.created_at)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;
  const apply = () => {
    f.q = el.querySelector("#spf-q").value.trim();
    f.kind = el.querySelector("#spf-kind").value;
    renderSpaces(el, ctx);
  };
  el.querySelector("#spf-go").onclick = apply;
  el.querySelector("#spf-q").addEventListener("keydown", (ev) => { if (ev.key === "Enter") apply(); });
}

export async function renderSpaceDetail(bodyEl, spaceId) {
  bodyEl.innerHTML = `<div class="loading-state">Loading space ${esc(spaceId)}…</div>`;
  const d = await api(`/api/spaces/${encodeURIComponent(spaceId)}`);
  const s = d.space;
  bodyEl.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Name &amp; Kind</div><div style="font-weight:650">${esc(s.name)} <span class="pill">${esc(s.kind)}</span></div><div class="kpi-sub">By ${esc(s.created_by || "system")}</div></div>
      <div class="kpi"><div class="kpi-label">Current Epoch</div><div class="kpi-val">${s.current_epoch}</div><div class="kpi-sub">${d.epochs.length} recorded epochs</div></div>
      <div class="kpi"><div class="kpi-label">Members / Tasks</div><div class="kpi-val">${d.members.length} / ${d.tasks.length}</div></div>
      <div class="kpi"><div class="kpi-label">Messages / Artifacts</div><div class="kpi-val">${d.messages.length} / ${d.artifacts.length}</div></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Epoch Entitlement Intersection History (${d.epochs.length})</div></div>
      <div class="card-body flush tbl-wrap">
        <table class="tbl">
          <thead><tr><th>Epoch</th><th>Participants</th><th>Permitted IFC Labels (Intersection)</th><th>End Reason</th><th>Started</th></tr></thead>
          <tbody>
            ${d.epochs.map((ep) => `
              <tr>
                <td class="mono"><b>ep ${ep.epoch}</b></td>
                <td class="mono" style="font-size:11px">${(ep.participants || []).join(", ") || "policy-scoped"}</td>
                <td>${(ep.permitted_labels_display || []).map((l) => `<span class="pill cyan" style="margin:1px">${esc(l)}</span>`).join("") || "—"}</td>
                <td style="font-size:11px;color:var(--muted)">${esc(ep.end_reason || (ep.ended_at ? "rotated" : "active"))}</td>
                <td class="mono" style="font-size:11px">${fmtTime(ep.started_at)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Recent Tasks in Space (${d.tasks.length})</div></div>
      <div class="card-body flush tbl-wrap">
        <table class="tbl">
          <thead><tr><th>Task</th><th>Role</th><th>Requester</th><th>Epoch</th><th>Status</th><th>Created</th></tr></thead>
          <tbody>
            ${d.tasks.map((t) => `
              <tr class="clickable" data-inspect-kind="task" data-inspect-id="${esc(t.task_id)}">
                <td>${entityLink(t.task_id, "task")}</td>
                <td><span class="pill violet">${esc(t.agent_role)}</span></td>
                <td>${esc(t.requested_by)}</td>
                <td class="mono">${t.epoch}</td>
                <td>${statusPill(t.status)}</td>
                <td class="mono" style="font-size:11px">${fmtTime(t.created_at)}</td>
              </tr>
            `).join("") || `<tr><td colspan="6" class="empty-state">No tasks in this space.</td></tr>`}
          </tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Artifacts (${d.artifacts.length})</div></div>
      <div class="card-body flush tbl-wrap">
        <table class="tbl">
          <thead><tr><th>Artifact</th><th>Name</th><th>Kind</th><th>Ver</th><th class="num">Size</th><th>Task</th></tr></thead>
          <tbody>
            ${d.artifacts.map((a) => `
              <tr>
                <td class="mono" style="font-size:11px">${esc(a.artifact_id)}</td>
                <td>${esc(a.title || a.name)}</td>
                <td><span class="pill">${esc(a.kind)}</span></td>
                <td class="mono">v${a.version || 1}</td>
                <td class="num">${fmtBytes(a.size_bytes)}</td>
                <td>${a.task_id ? entityLink(a.task_id, "task") : "—"}</td>
              </tr>
            `).join("") || `<tr><td colspan="6" class="empty-state">No artifacts.</td></tr>`}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

// ============================================================================
// 10. READ-ONLY SQL & DATABASE EXPLORER
// ============================================================================
export async function renderDatabase(el, ctx) {
  const ov = await api("/api/db/overview");
  const st = ctx.sqlState;

  el.innerHTML = `
    <div class="card">
      <div class="card-head">
        <div class="card-title">Read-Only PostgreSQL Diagnostic Console <span class="pill ok">SET TRANSACTION READ ONLY · 5s timeout</span></div>
        <div class="toolbar">
          <select class="sel" id="sql-db">
            ${ov.databases.map((d) => `<option value="${esc(d.name)}" ${st.db === d.name ? "selected" : ""}>${esc(d.name)} (${fmtBytes(d.size_bytes)})</option>`).join("")}
          </select>
          <button class="btn sm primary" id="sql-run">▶ Run Query (⌘↵)</button>
        </div>
      </div>
      <div class="card-body" style="display:flex;flex-direction:column;gap:8px">
        <div class="toolbar">
          <span style="font-size:11px;color:var(--muted)">Templates:</span>
          ${ov.templates.map((t) => `<button class="btn sm" data-tpl="${esc(t.id)}">${esc(t.title)}</button>`).join("")}
        </div>
        <textarea class="sql-box" id="sql-input" spellcheck="false">${esc(st.sql)}</textarea>
        <div id="sql-result"></div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-head"><div class="card-title">Conclave Databases &amp; Tables (Click table to query)</div></div>
        <div class="card-body" style="max-height:420px;overflow-y:auto">
          ${ov.databases.map((d) => `
            <details ${d.name === st.db ? "open" : ""} style="margin-bottom:8px">
              <summary style="cursor:pointer;font-weight:650;padding:4px 0">
                <span class="mono">${esc(d.name)}</span> · ${fmtBytes(d.size_bytes)} · ${d.table_count} tables · ${d.active_connections} conns
              </summary>
              <table class="tbl" style="margin-top:4px">
                <thead><tr><th>Table</th><th class="num">Est Rows</th><th class="num">Size</th></tr></thead>
                <tbody>
                  ${(d.tables || []).map((tb) => `
                    <tr class="clickable" data-pick-db="${esc(d.name)}" data-pick-tbl="${esc(tb.table_name)}">
                      <td class="mono">${esc(tb.table_name)}</td>
                      <td class="num">${fmtNum(tb.est_rows)}</td>
                      <td class="num">${fmtBytes(tb.total_bytes)}</td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </details>
          `).join("")}
        </div>
      </div>

      <div class="card">
        <div class="card-head"><div class="card-title">Live PostgreSQL Activity (<code>pg_stat_activity</code> · ${ov.activity.length})</div></div>
        <div class="card-body flush tbl-wrap" style="max-height:420px;overflow-y:auto">
          <table class="tbl">
            <thead><tr><th>PID</th><th>DB</th><th>State</th><th>Wait</th><th>Query</th></tr></thead>
            <tbody>
              ${ov.activity.map((a) => `
                <tr>
                  <td class="mono">${a.pid}</td>
                  <td class="mono" style="font-size:11px">${esc(a.datname)}</td>
                  <td>${statusPill(a.state || "idle")}</td>
                  <td class="mono" style="font-size:10.8px;color:var(--muted)">${esc(a.wait_event || "—")}</td>
                  <td class="mono trunc" style="max-width:260px;font-size:10.8px">${esc(a.query || "—")}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  const inputEl = el.querySelector("#sql-input");
  const dbEl = el.querySelector("#sql-db");
  const resEl = el.querySelector("#sql-result");

  async function executeSql() {
    st.db = dbEl.value;
    st.sql = inputEl.value;
    resEl.innerHTML = `<div class="loading-state">Running read-only query on ${esc(st.db)}…</div>`;
    try {
      const r = await api("/api/db/query", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ db: st.db, sql: st.sql, max_rows: 250 }),
      });
      resEl.innerHTML = `
        <div style="display:flex;justify-content:space-between;font-size:11.5px;color:var(--muted);margin-bottom:6px">
          <span><b>${r.row_count}</b> row(s) returned${r.truncated ? " (capped at 250)" : ""}</span>
          <span class="mono">${r.elapsed_ms}ms on ${esc(r.db)}</span>
        </div>
        <div class="tbl-wrap" style="max-height:360px;border:1px solid var(--border);border-radius:7px">
          <table class="tbl">
            <thead><tr>${r.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
            <tbody>
              ${r.rows.map((row) => `
                <tr>${r.columns.map((c) => {
                  const v = row[c];
                  if (v === null || v === undefined) return `<td style="color:var(--muted)">null</td>`;
                  if (typeof v === "string" && /^(t|sp|ps|sbx|aud)_[a-f0-9]{12,24}$/.test(v)) return `<td>${entityLink(v)}</td>`;
                  const str = typeof v === "object" ? JSON.stringify(v) : String(v);
                  return `<td class="mono" style="font-size:11px;max-width:340px;word-break:break-word">${esc(str.slice(0, 400))}</td>`;
                }).join("")}</tr>
              `).join("") || `<tr><td colspan="${Math.max(1, r.columns.length)}" class="empty-state">Query returned 0 rows.</td></tr>`}
            </tbody>
          </table>
        </div>
      `;
    } catch (err) {
      resEl.innerHTML = `<div class="err-banner">${esc(err.message)}</div>`;
    }
  }

  el.querySelector("#sql-run").onclick = executeSql;
  inputEl.addEventListener("keydown", (ev) => {
    if ((ev.metaKey || ev.ctrlKey) && ev.key === "Enter") { ev.preventDefault(); executeSql(); }
  });
  el.querySelectorAll("[data-tpl]").forEach((btn) => {
    btn.onclick = () => {
      const tpl = ov.templates.find((x) => x.id === btn.dataset.tpl);
      if (!tpl) return;
      dbEl.value = tpl.db;
      inputEl.value = tpl.sql;
      executeSql();
    };
  });
  el.querySelectorAll("[data-pick-tbl]").forEach((row) => {
    row.onclick = () => {
      dbEl.value = row.dataset.pickDb;
      inputEl.value = `SELECT *\nFROM "${row.dataset.pickTbl}"\nLIMIT 50`;
      executeSql();
    };
  });
}
