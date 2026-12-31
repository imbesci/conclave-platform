export function buildRows(task, foldLoops) {
  const rows = [];
  for (const tr of task.turns || []) {
    const byLane = new Map();
    for (const c of tr.calls || []) {
      if (!byLane.has(c.lane)) byLane.set(c.lane, []);
      byLane.get(c.lane).push(c);
    }
    const lanesHit = Array.from(byLane.keys()).sort((a, b) => a - b);
    const prev = rows[rows.length - 1];
    const canFold =
      foldLoops &&
      prev &&
      prev.role === tr.role &&
      lanesHit.length === 1 &&
      prev.lanesHit.length === 1 &&
      prev.lanesHit[0] === lanesHit[0] &&
      lanesHit[0] !== 7;

    if (canFold) {
      prev.turns.push(tr);
      prev.seqEnd = tr.seq;
      prev.tokens += tr.tokens;
      prev.inTokens += tr.inTokens || 0;
      prev.outTokens += tr.outTokens || 0;
      prev.cacheRead += tr.cacheRead || 0;
      prev.cost += tr.cost;
      prev.foldCount += 1;
      const lane = lanesHit[0];
      prev.byLane.set(lane, (prev.byLane.get(lane) || []).concat(byLane.get(lane)));
    } else {
      rows.push({
        rowIdx: rows.length,
        seqStart: tr.seq,
        seqEnd: tr.seq,
        role: tr.role,
        convId: tr.convId,
        turns: [tr],
        lanesHit,
        byLane,
        tokens: tr.tokens,
        inTokens: tr.inTokens || 0,
        outTokens: tr.outTokens || 0,
        cacheRead: tr.cacheRead || 0,
        cost: tr.cost,
        foldCount: 1,
        isFinal: lanesHit.length === 0,
      });
    }
  }
  return rows;
}

export function defaultSelection(rows) {
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    for (const l of r.lanesHit) {
      if ((r.byLane.get(l) || []).some((c) => c.isError)) {
        return { type: "peg", rowIdx: i, lane: l };
      }
    }
  }
  return { type: "peg", rowIdx: 0, lane: rows[0]?.lanesHit[0] ?? -1 };
}
