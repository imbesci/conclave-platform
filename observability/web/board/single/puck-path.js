import { laneX, slotX } from "../geometry.js";
import { ROLE_COLORS, SLOT_COLORS } from "../icons.js";

export function tracePuckPath(board) {
  const { rows, rowY, SLOT_TOP } = board;
  const path = {
    edges: [],
    rowSpecialNode: new Map(),
    lastPosByRole: {},
    delegateOriginByRole: {},
    nextSubIdx: 1,
  };

  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    const y = rowY(i);
    const color = ROLE_COLORS[r.role] || "var(--chart-1)";
    const sources = findSources(board, path, r, y);
    const targets = findTargets(board, path, i, color);

    connect(path, r, { step: i + 1, color, y }, sources, targets);
    if (r.isFinal && r.role === "lead") {
      const slot = slotX(board.task.outcomeSlot);
      path.edges.push({
        step: i + 1,
        color,
        x1: targets[0].x,
        y1: y,
        x2: slot,
        y2: SLOT_TOP + 17,
        dashed: false,
      });
    }
    if (r.isFinal && r.role !== "lead") returnToLead(board, path, i, targets[0]);
    rememberDelegates(path, r, y);
    path.lastPosByRole[r.role] = targets;
  }

  dropUnfinishedPucks(board, path);
  return { edges: path.edges, rowSpecialNode: path.rowSpecialNode };
}

function findSources({ midX, HEADER_H, ROW_H, BOARD_TOP }, path, r, y) {
  const last = path.lastPosByRole[r.role];
  if (last) return last;
  if (r.role === "lead") return [{ x: midX, y: HEADER_H + 17 }];
  if (path.delegateOriginByRole[r.role]) return [path.delegateOriginByRole[r.role]];
  return [{ x: laneX(7), y: Math.max(BOARD_TOP, y - ROW_H) }];
}

function findTargets({ task, rows, rowY }, path, i, color) {
  const r = rows[i];
  const y = rowY(i);
  if (!r.isFinal) return r.lanesHit.map((l) => ({ x: laneX(l), y, lane: l }));
  if (r.role !== "lead") {
    const retX = laneX(7);
    path.rowSpecialNode.set(i, { x: retX, y, label: "↩ report", color });
    return [{ x: retX, y, lane: -2 }];
  }
  const sx = slotX(task.outcomeSlot);
  path.rowSpecialNode.set(i, { x: sx, y, label: "reply", color });
  return [{ x: sx, y, lane: -1 }];
}

function connect({ edges, lastPosByRole }, r, { step, color, y }, sources, targets) {
  if (sources.length > 1 && targets.length > 1) {
    const cx = sources.reduce((s, p) => s + p.x, 0) / sources.length;
    const cy = sources[0].y + (y - sources[0].y) * 0.36;
    for (const s of sources) edges.push({ step, color, x1: s.x, y1: s.y, x2: cx, y2: cy, dashed: false });
    for (const t of targets) edges.push({ step, color, x1: cx, y1: cy, x2: t.x, y2: t.y, dashed: false });
    return;
  }
  const isFork = r.role !== "lead" && !lastPosByRole[r.role];
  for (const s of sources) {
    for (const t of targets) {
      edges.push({ step, color, x1: s.x, y1: s.y, x2: t.x, y2: t.y, dashed: isFork });
    }
  }
}

function returnToLead({ task, rows, rowY }, { edges }, i, from) {
  const color = ROLE_COLORS[rows[i].role] || "var(--chart-1)";
  const nextLeadIdx = rows.findIndex((nr, idx) => idx > i && nr.role === "lead");
  if (nextLeadIdx === -1) return;
  const nl = rows[nextLeadIdx];
  const nx = nl.isFinal ? slotX(task.outcomeSlot) : laneX(nl.lanesHit[0]);
  edges.push({
    step: nextLeadIdx + 1,
    color,
    x1: from.x,
    y1: rowY(i),
    x2: nx,
    y2: rowY(nextLeadIdx),
    dashed: true,
  });
}

function rememberDelegates(path, r, y) {
  if (!r.byLane.has(7)) return;
  const delCalls = r.byLane.get(7).length;
  for (let k = 0; k < delCalls; k++) {
    path.delegateOriginByRole[`subagent-${path.nextSubIdx++}`] = { x: laneX(7), y };
  }
}

function dropUnfinishedPucks({ task, rows, maxStep, SLOT_TOP }, { edges, lastPosByRole }) {
  const hasLeadFinal = rows.some((r) => r.role === "lead" && r.isFinal);
  if (hasLeadFinal || !lastPosByRole["lead"]) return;
  const slot = { x2: slotX(task.outcomeSlot), y2: SLOT_TOP + 17 };
  const dropCol = SLOT_COLORS[task.outcomeSlot] || "var(--chart-1)";
  for (const s of lastPosByRole["lead"]) {
    edges.push({ step: maxStep, color: dropCol, x1: s.x, y1: s.y, ...slot, dashed: true });
  }
  if (task.outcomeSlot !== "cancelled") return;
  for (const [role, positions] of Object.entries(lastPosByRole)) {
    if (role === "lead") continue;
    const subReturned = rows.some((r) => r.role === role && r.isFinal);
    if (!subReturned && positions.length) {
      const p = positions[0];
      edges.push({
        step: maxStep,
        color: ROLE_COLORS[role] || dropCol,
        x1: p.x,
        y1: p.y,
        ...slot,
        dashed: true,
      });
    }
  }
}
