export const ROLE_COLORS = {
  lead: "var(--chart-1)",
  "subagent-1": "var(--chart-2)",
  "subagent-2": "var(--chart-3)",
  "subagent-3": "var(--chart-5)",
  "run-b": "var(--chart-4)",
};

export const SLOT_COLORS = {
  answer: "var(--success)",
  deliverable: "var(--chart-2)",
  interactive: "var(--chart-1)",
  approved_action: "var(--chart-5)",
  blocked: "var(--warning)",
  cancelled: "var(--destructive)",
};

export const SVG_ICONS = {
  play: `<svg viewBox="0 0 16 16" width="12" height="12" fill="currentColor"><path d="M4.2 2.8l9 5.2-9 5.2V2.8z"/></svg>`,
  pause: `<svg viewBox="0 0 16 16" width="12" height="12" fill="currentColor"><rect x="3.5" y="3" width="3.2" height="10" rx="1"/><rect x="9.3" y="3" width="3.2" height="10" rx="1"/></svg>`,
  sun: `<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="10" cy="10" r="3.6"/><path d="M10 2.4v1.8M10 15.8v1.8M2.4 10h1.8M15.8 10h1.8M4.6 4.6l1.3 1.3M14.1 14.1l1.3 1.3M15.4 4.6l-1.3 1.3M5.9 14.1l-1.3 1.3"/></svg>`,
  moon: `<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M16.4 12.2A6.8 6.8 0 0 1 7.8 3.6 6.8 6.8 0 1 0 16.4 12.2z"/></svg>`,
  lock: `<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="7" width="9" height="6.5" rx="1.5"/><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2"/></svg>`,
  branch: `<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="4.5" cy="3.5" r="1.5"/><circle cx="11.5" cy="5.5" r="1.5"/><circle cx="4.5" cy="12.5" r="1.5"/><path d="M4.5 5v6M11.5 7c0 2.5-3 3-7 3"/></svg>`,
  copy: `<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="5.5" y="5.5" width="7.5" height="8" rx="1.5"/><path d="M3.5 10.5H3a1.5 1.5 0 0 1-1.5-1.5V3A1.5 1.5 0 0 1 3 1.5h6A1.5 1.5 0 0 1 10.5 3v.5"/></svg>`,
  shield: `<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M8 1.8l5 2v4.1c0 3.1-2.1 5.4-5 6.3-2.9-.9-5-3.2-5-6.3V3.8l5-2z"/></svg>`,
  space: `<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="2.2" y="2.8" width="11.6" height="10.4" rx="2"/><path d="M2.2 6.2h11.6"/></svg>`,
};

export const LANE_ICON_PATHS = [
  `<path d="M4.5 2.5h5l3 3v8a1 1 0 0 1-1 1h-7a1 1 0 0 1-1-1v-10a1 1 0 0 1 1-1z"/><path d="M9.5 2.5v3h3"/>`,
  `<ellipse cx="8" cy="4.2" rx="4.8" ry="1.8"/><path d="M3.2 4.2v7.6c0 1 2.1 1.8 4.8 1.8s4.8-.8 4.8-1.8V4.2"/><path d="M3.2 8c0 1 2.1 1.8 4.8 1.8s4.8-.8 4.8-1.8"/>`,
  `<circle cx="6.2" cy="5.5" r="2"/><path d="M2.5 13c.4-2.1 2-3.2 3.7-3.2s3.3 1.1 3.7 3.2"/><circle cx="11.5" cy="6.2" r="1.5"/><path d="M11.5 9.8c1.1.2 2 .9 2.3 2.2"/>`,
  `<circle cx="7.2" cy="7.2" r="4.2"/><path d="M10.4 10.4L13.5 13.5"/>`,
  `<rect x="2.2" y="3" width="11.6" height="10" rx="1.8"/><path d="M5 6.8l2 1.7-2 1.7M8.5 10.2h2.8"/>`,
  `<rect x="2.5" y="2.8" width="11" height="10.4" rx="1.5"/><path d="M2.5 6.5h11M6.5 6.5v6.7"/>`,
  `<rect x="2.5" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="9" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="2.5" y="9" width="4.5" height="4.5" rx="1"/><rect x="9" y="9" width="4.5" height="4.5" rx="1"/>`,
  `<circle cx="4.5" cy="3.5" r="1.5"/><circle cx="11.5" cy="5.5" r="1.5"/><circle cx="4.5" cy="12.5" r="1.5"/><path d="M4.5 5v6M11.5 7c0 2.5-3 3-7 3"/>`,
  `<path d="M8 2.2l4.8 1.9v3.8c0 2.9-2 5-4.8 5.9-2.8-.9-4.8-3-4.8-5.9V4.1L8 2.2z"/>`,
];
