import { clearSpaceScope, jumpTo } from "../../runs/loading.js";
import { toggleTheme } from "../theme.js";
import { hideJumpDropdown, renderJumpDropdown } from "../../sidebar/jump-dropdown.js";
import { updateSidebarNavUI } from "../../sidebar/space-banner.js";
import { state } from "../../state.js";

export function bindTopbar() {
  document.getElementById("btnTheme").addEventListener("click", toggleTheme);
  document.getElementById("brandHome").addEventListener("click", () => {
    state.sidebarNav = "runs";
    updateSidebarNavUI();
    void clearSpaceScope();
  });

  const jumpInput = document.getElementById("jumpInput");
  document.getElementById("jumpForm").addEventListener("submit", (e) => {
    e.preventDefault();
    if (jumpInput.value.trim()) void jumpTo(jumpInput.value.trim());
  });
  jumpInput.addEventListener("focus", () => renderJumpDropdown(jumpInput.value));
  jumpInput.addEventListener("input", () => renderJumpDropdown(jumpInput.value));
  jumpInput.addEventListener("blur", () => setTimeout(hideJumpDropdown, 140));
}
