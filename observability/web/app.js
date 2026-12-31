import { loadSpaces, loadTasks, openCompare, openGalton, openSpace, openTask } from "./runs/loading.js";
import { bindEvents } from "./shell/events/index.js";
import { initTheme } from "./shell/theme.js";

async function init() {
  initTheme();
  bindEvents();
  void loadSpaces();

  const params = new URLSearchParams(window.location.search);
  const paramSpace = params.get("space");
  const paramTask = params.get("task");
  const paramView = params.get("view");
  const paramA = params.get("a");
  const paramB = params.get("b");

  if (paramSpace) {
    if (paramView === "galton") {
      await openSpace(paramSpace, { openView: "galton" });
    } else if (paramTask) {
      await openSpace(paramSpace, { keepActiveTask: true });
      await openTask(paramTask);
    } else {
      await openSpace(paramSpace);
    }
    return;
  }

  await loadTasks(!paramTask && !paramView);
  if (paramView === "compare" && paramA && paramB) {
    await openCompare(paramA, paramB);
  } else if (paramView === "galton") {
    await openGalton(null);
  } else if (paramTask) {
    await openTask(paramTask);
  }
}

void init();
