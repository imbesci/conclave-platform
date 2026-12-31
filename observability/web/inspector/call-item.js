import { esc } from "../text/formatting.js";

export function callItem(c) {
  return `
    <div class="call-item ${c.isError ? "err" : ""}">
      <div class="call-top">
        <span class="call-name">${esc(c.name)}</span>
        <span class="badge ${c.isError ? "err" : "ok"}">${c.isError ? "ERROR" : "OK"}</span>
      </div>
      <div class="call-args">${esc(c.args || "(no args)")}</div>
      ${c.resultPreview ? `<div class="call-res">${esc(c.resultPreview)}</div>` : ""}
    </div>`;
}
