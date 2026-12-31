import { openSpace, openTask } from "../runs/loading.js";
import { state } from "../state.js";
import { esc, fmtCost } from "../text/formatting.js";

export function renderJumpDropdown(query) {
  const dd = document.getElementById("jumpDropdown");
  const q = (query || "").trim().toLowerCase();
  const spaceHits = state.spaces
    .filter((s) => !q || s.spaceId.toLowerCase().includes(q) || s.name.toLowerCase().includes(q))
    .slice(0, 5);
  const taskHits = state.tasks
    .filter(
      (t) =>
        !q ||
        t.taskId.toLowerCase().includes(q) ||
        (t.prompt || "").toLowerCase().includes(q) ||
        t.spaceName.toLowerCase().includes(q),
    )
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
        </div>`,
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
        </div>`,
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

export function hideJumpDropdown() {
  document.getElementById("jumpDropdown").hidden = true;
}
