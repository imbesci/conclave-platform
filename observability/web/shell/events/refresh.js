import { apiGet } from "../../api.js";
import { renderBoard } from "../../board/board.js";
import { renderSummary } from "../../board/summary.js";
import { loadSpaces, loadTasks, openGalton, openTask } from "../../runs/loading.js";
import { state } from "../../state.js";

export function bindRefresh() {
  document.getElementById("btnRefresh").addEventListener("click", () => {
    void loadSpaces();
    void loadTasks(false);
    if (state.view === "single" && state.activeTaskId) void openTask(state.activeTaskId);
    else if (state.view === "galton")
      void openGalton(state.checkedIds.size >= 2 ? Array.from(state.checkedIds) : null);
  });

  document.getElementById("btnAutoRefresh").addEventListener("click", () => {
    state.autoRefresh = !state.autoRefresh;
    const btn = document.getElementById("btnAutoRefresh");
    btn.classList.toggle("live-on", state.autoRefresh);
    document.getElementById("liveLabel").textContent = state.autoRefresh ? "Live" : "Live";
    clearInterval(state.refreshTimer);
    if (state.autoRefresh) {
      state.refreshTimer = setInterval(() => {
        void loadTasks(false);
        if (state.view === "single" && state.activeTaskId && !state.playing) {
          apiGet(`/api/tasks/${encodeURIComponent(state.activeTaskId)}/plinko`)
            .then((d) => {
              state.activeTask = d.task;
              renderSummary();
              renderBoard();
            })
            .catch(() => {});
        }
      }, 4000);
    }
  });
}
