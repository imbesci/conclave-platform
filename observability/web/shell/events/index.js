import { bindInspectorTabs } from "./inspector-tabs.js";
import { bindKeyboard } from "./keyboard.js";
import { bindMobile } from "./mobile.js";
import { bindPlayback } from "./playback.js";
import { bindRefresh } from "./refresh.js";
import { bindSidebar } from "./sidebar.js";
import { bindTopbar } from "./topbar.js";
import { bindViewSwitch } from "./view-switch.js";

export function bindEvents() {
  bindTopbar();
  bindSidebar();
  bindViewSwitch();
  bindInspectorTabs();
  bindPlayback();
  bindMobile();
  bindRefresh();
  bindKeyboard();
}
