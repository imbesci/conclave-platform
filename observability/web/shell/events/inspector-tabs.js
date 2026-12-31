import { renderInspector } from "../../inspector/inspector.js";
import { loadLogsForActive } from "../../runs/loading.js";
import { state } from "../../state.js";

export function bindInspectorTabs() {
  document.querySelectorAll(".itabs-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.inspectorTab = btn.dataset.itab;
      document.querySelectorAll(".itabs-btn").forEach((x) => x.classList.toggle("active", x === btn));
      if (state.inspectorTab === "logs") void loadLogsForActive();
      else renderInspector();
    });
  });
}
