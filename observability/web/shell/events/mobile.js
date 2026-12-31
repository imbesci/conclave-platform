import { playDrop, stepTurn } from "../../board/playback.js";
import { closeMobileOverlays, openMobileDrawer, openMobileSearch, openMobileSheet } from "../mobile.js";
import { state } from "../../state.js";

export function bindMobile() {
  document.getElementById("btnMobileMenu")?.addEventListener("click", openMobileDrawer);
  document.getElementById("btnMobileContext")?.addEventListener("click", openMobileDrawer);
  document.getElementById("btnCloseDrawer")?.addEventListener("click", closeMobileOverlays);
  document.getElementById("btnCloseSheet")?.addEventListener("click", closeMobileOverlays);
  document.getElementById("sheetHandle")?.addEventListener("click", closeMobileOverlays);
  document.getElementById("mobileBackdrop")?.addEventListener("click", closeMobileOverlays);
  document.getElementById("btnMobileSearch")?.addEventListener("click", openMobileSearch);

  document.getElementById("btnBoardZoom")?.addEventListener("click", () => {
    state.mobileFitMode = !state.mobileFitMode;
    const wrap = document.getElementById("boardWrap");
    wrap?.classList.toggle("fit-mode", state.mobileFitMode);
    const btn = document.getElementById("btnBoardZoom");
    if (btn) {
      btn.textContent = state.mobileFitMode ? "Zoom 1:1" : "Fit";
      btn.classList.toggle("toggled", state.mobileFitMode);
    }
  });

  document.getElementById("dockPlay")?.addEventListener("click", playDrop);
  document.getElementById("dockPrev")?.addEventListener("click", () => stepTurn(-1));
  document.getElementById("dockNext")?.addEventListener("click", () => stepTurn(1));
  document.getElementById("dockInspect")?.addEventListener("click", openMobileSheet);
}
