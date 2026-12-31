import { state } from "../state.js";
import { esc } from "../text/formatting.js";
import { renderInspector } from "./inspector.js";

export function renderLogsPanel(el) {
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
}
