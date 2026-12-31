export function showTooltip(evt, html) {
  const tt = document.getElementById("pegTooltip");
  const stageRect = document.querySelector(".board-stage").getBoundingClientRect();
  const x = Math.max(95, Math.min(stageRect.width - 95, evt.clientX - stageRect.left));
  const y = Math.max(46, evt.clientY - stageRect.top);
  tt.style.left = `${x}px`;
  tt.style.top = `${y}px`;
  tt.innerHTML = html;
  tt.hidden = false;
}

export function hideTooltip() {
  document.getElementById("pegTooltip").hidden = true;
}
