import { state } from "../state.js";

export function updateUrl(params) {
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

export function parseJumpInput(raw) {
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
