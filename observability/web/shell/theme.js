import { SVG_ICONS } from "../board/icons.js";

export function initTheme() {
  const saved = localStorage.getItem("conclave_obs_theme");
  const theme = saved || (window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  document.documentElement.setAttribute("data-theme", theme);
  document.getElementById("btnTheme").innerHTML = theme === "light" ? SVG_ICONS.moon : SVG_ICONS.sun;
  document.getElementById("playIcon").innerHTML = SVG_ICONS.play;
  const dpi = document.getElementById("dockPlayIcon");
  if (dpi) dpi.innerHTML = SVG_ICONS.play;
}

export function toggleTheme() {
  const cur = document.documentElement.getAttribute("data-theme") || "dark";
  const next = cur === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  localStorage.setItem("conclave_obs_theme", next);
  document.getElementById("btnTheme").innerHTML = next === "light" ? SVG_ICONS.moon : SVG_ICONS.sun;
}
