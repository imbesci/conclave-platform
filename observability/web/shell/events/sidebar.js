import { loadSpaces, loadTasks } from "../../runs/loading.js";
import { renderSidebarList } from "../../sidebar/run-list.js";
import { updateSidebarNavUI } from "../../sidebar/space-banner.js";
import { state } from "../../state.js";

export function bindSidebar() {
  document.querySelectorAll("#sidebarNav .nav-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      state.sidebarNav = tab.dataset.nav;
      updateSidebarNavUI();
      if (state.sidebarNav === "spaces") void loadSpaces();
      renderSidebarList();
    });
  });

  let searchTimer = null;
  document.getElementById("searchInput").addEventListener("input", (e) => {
    state.searchQuery = e.target.value.trim();
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      if (state.sidebarNav === "spaces") void loadSpaces();
      else void loadTasks(false);
    }, 170);
  });

  document.querySelectorAll("#statusPills .pill").forEach((p) => {
    p.addEventListener("click", () => {
      state.statusFilter = p.dataset.status;
      document.querySelectorAll("#statusPills .pill").forEach((x) => x.classList.toggle("active", x === p));
      void loadTasks(false);
    });
  });
}
