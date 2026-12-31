import { playDrop, stepTurn } from "../../board/playback.js";
import { hideJumpDropdown } from "../../sidebar/jump-dropdown.js";

export function bindKeyboard() {
  const jumpInput = document.getElementById("jumpInput");
  document.addEventListener("keydown", (e) => {
    const tag = (e.target?.tagName || "").toLowerCase();
    const inInput = tag === "input" || tag === "textarea";
    if ((e.key === "/" || ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k")) && !inInput) {
      e.preventDefault();
      jumpInput.focus();
      jumpInput.select();
      return;
    }
    if (e.key === "Escape") {
      hideJumpDropdown();
      if (inInput) e.target.blur();
      return;
    }
    if (inInput) return;
    if (e.key === " ") {
      e.preventDefault();
      playDrop();
    } else if (e.key === "ArrowUp" || e.key === "k") {
      e.preventDefault();
      stepTurn(-1);
    } else if (e.key === "ArrowDown" || e.key === "j") {
      e.preventDefault();
      stepTurn(1);
    } else if (e.key.toLowerCase() === "f") {
      document.getElementById("btnFold").click();
    } else if (e.key.toLowerCase() === "r") {
      document.getElementById("btnRefresh").click();
    }
  });
}
