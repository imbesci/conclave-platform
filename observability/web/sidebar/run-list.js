import { SVG_ICONS } from "../board/icons.js";
import { openSpace, openTask } from "../runs/loading.js";
import { renderSelectionBar, renderSpaceBanner } from "./space-banner.js";
import { state } from "../state.js";
import { esc, fmtAgo, fmtCost } from "../text/formatting.js";

export function renderSidebarList() {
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
                    .map(
                      (c) =>
                        `<span class="tr-child" title="${esc(c.taskId)} (${esc(c.status)})">${esc(c.agentRole)} · ${esc(c.taskId.slice(0, 10))}</span>`,
                    )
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
