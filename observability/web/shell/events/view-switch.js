import { openCompare, openGalton, openTask } from "../../runs/loading.js";
import { renderSidebarList } from "../../sidebar/run-list.js";
import { state } from "../../state.js";

export function bindViewSwitch() {
  document.querySelectorAll("#modeSwitch .seg, #mobileModeSwitch .seg").forEach((btn) => {
    btn.addEventListener("click", () => {
      const v = btn.dataset.view;
      if (v === "single") {
        const tid = state.activeTaskId || state.tasks[0]?.taskId;
        if (tid) void openTask(tid);
      } else if (v === "compare") {
        const picked = Array.from(state.checkedIds);
        const withHarness = state.tasks.filter((t) => t.hasHarness);
        if (picked.length >= 2) void openCompare(picked[0], picked[1]);
        else if (withHarness.length >= 2) void openCompare(withHarness[0].taskId, withHarness[1].taskId);
      } else if (v === "galton") {
        const picked = Array.from(state.checkedIds);
        void openGalton(picked.length >= 2 ? picked : null);
      }
    });
  });

  document.getElementById("btnSelCompare").addEventListener("click", () => {
    const picked = Array.from(state.checkedIds);
    if (picked.length === 2) void openCompare(picked[0], picked[1]);
  });
  document.getElementById("btnSelGalton").addEventListener("click", () => {
    const picked = Array.from(state.checkedIds);
    if (picked.length >= 2) void openGalton(picked);
  });
  document.getElementById("btnSelClear").addEventListener("click", () => {
    state.checkedIds.clear();
    renderSidebarList();
  });
}
