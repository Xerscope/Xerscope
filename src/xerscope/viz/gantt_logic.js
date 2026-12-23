// The Gantt's relationships: where each link runs, how it is drawn, and which activities a driving path
// holds. Pure helpers, put before gantt.js in the same module (viz/gantt.py: gantt_assets).
const DRIVING = 1, ON_PATH = 2, P6_DRIVING = 4; // bits of a link's flags (viz/gantt_logic.py)
const CORNER_PX = 5, STUB_PX = 9, LANE_PX = 5;

// [from, to, type, label, change, flags, notes] -> a named link; `hasP6Driving`: the update holds P6's dates,
// which then say what drives, else the recalculation does
const readLink = ([from, to, type, label, change, flags, notes], hasP6Driving) => ({
  from, to, type, label, change, notes,
  isDriving: Boolean(flags & (hasP6Driving && change !== "deleted" ? P6_DRIVING : DRIVING)),
  isRecalculatedDriving: Boolean(flags & DRIVING),
  isOnPath: Boolean(flags & ON_PATH),
});

// The family of a link: what colours it and which legend button shows or hides it. A change says more
// than the path, the path more than driving.
const linkFamily = (link) => link.change || (link.isOnPath ? "path" : link.isDriving ? "driving" : "other");

// a driving link of the update shown: a deleted one drives no more
const stillDrives = (link) => link.isDriving && link.change !== "deleted";

// [key, value] pairs -> key: its values, in their order
const grouped = (pairs) => {
  const groups = new Map();
  for (const [key, value] of pairs) {
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(value);
  }
  return groups;
};

// The activities that drive `taskId`, itself included: its driving links followed back to the start.
const drivingPathOf = (taskId, links) => {
  const driversOf = grouped(links.filter(stillDrives).map((link) => [link.to, link.from]));
  const reached = new Set([taskId]);
  const waiting = [taskId];
  while (waiting.length) {
    for (const driver of driversOf.get(waiting.pop()) || []) {
      if (reached.has(driver)) continue;
      reached.add(driver);
      waiting.push(driver);
    }
  }
  return reached;
};

// The sequence of `taskId`: what drives it (drivingPathOf), and the chain it drives in turn, one successor
// at a time, the one on the longest path first.
const sequenceOf = (taskId, links) => {
  const sequence = drivingPathOf(taskId, links);
  const drivenBy = grouped(links.filter(stillDrives).map((link) => [link.from, link]));
  let current = taskId;
  for (;;) {
    const onward = (drivenBy.get(current) || []).filter((link) => !sequence.has(link.to));
    const next = onward.find((link) => link.isOnPath) || onward[0];
    if (!next) return sequence;
    sequence.add(next.to);
    current = next.to;
  }
};

// The corners of a link, from its driving end to its driven end, as P6 routes it. `from` and `to` are
// {x, y, half}: the end of a bar, the middle of its row, half the bar's height; `lane` spreads the links
// that enter the same activity.
const linkCorners = (type, from, to, lane, rowPx) => {
  const leavesLeft = type === "SS" || type === "SF";
  const entersRight = type === "FF" || type === "SF";
  const shift = lane * LANE_PX;
  if (type === "FS" && to.x >= from.x) { // down (or up) into the start of the bar
    const x = to.x + 4 + shift;
    const edge = to.y + (to.y > from.y ? -to.half : to.half);
    return [[from.x, from.y], [x, from.y], [x, edge]];
  }
  if (type === "SS" || type === "FF") { // round the outside of both bars
    const x = leavesLeft ? Math.min(from.x, to.x) - STUB_PX - shift : Math.max(from.x, to.x) + STUB_PX + shift;
    return [[from.x, from.y], [x, from.y], [x, to.y], [to.x, to.y]];
  }
  // back in time: out, along the edge of the driven row, then in
  const out = from.x + (leavesLeft ? -1 : 1) * (STUB_PX + shift);
  const into = to.x + (entersRight ? 1 : -1) * (STUB_PX + shift);
  const between = to.y + (to.y > from.y ? -rowPx / 2 : rowPx / 2);
  return [[from.x, from.y], [out, from.y], [out, between], [into, between], [into, to.y], [to.x, to.y]];
};

// An SVG path through `corners`, each corner rounded
const roundedPath = (corners) => {
  let path = `M${corners[0][0]},${corners[0][1]}`;
  for (let i = 1; i < corners.length - 1; i++) {
    const [x, y] = corners[i];
    const towards = ([otherX, otherY]) => {
      const length = Math.hypot(otherX - x, otherY - y) || 1;
      const radius = Math.min(CORNER_PX, length / 2) / length;
      return `${x + (otherX - x) * radius},${y + (otherY - y) * radius}`;
    };
    path += ` L${towards(corners[i - 1])} Q${x},${y} ${towards(corners[i + 1])}`;
  }
  const last = corners[corners.length - 1];
  return `${path} L${last[0]},${last[1]}`;
};

// A triangle at the driven end, pointing the way the link arrives
const arrowHead = (corners) => {
  const [x, y] = corners[corners.length - 1];
  const [fromX, fromY] = corners[corners.length - 2];
  if (Math.abs(x - fromX) < 0.5) {
    const back = y > fromY ? -6 : 6;
    return `M${x},${y} l-3.5,${back} h7 Z`;
  }
  const back = x > fromX ? -6 : 6;
  return `M${x},${y} l${back},-3.5 v7 Z`;
};

// The middle of the longest vertical run: where the cross of a deleted link and the label go
const middleOf = (corners) => {
  let best = [corners[0][0], corners[0][1], -1];
  for (let i = 1; i < corners.length; i++) {
    const [x, y] = corners[i];
    const [fromX, fromY] = corners[i - 1];
    const length = Math.abs(y - fromY);
    if (x === fromX && length > best[2]) best = [x, (y + fromY) / 2, length];
  }
  return { x: best[0], y: best[1] };
};

// [start, finish] spans joined when they overlap or are at most `gapMs` apart: where the longest path runs under a WBS row
const mergedSpans = (spans, gapMs) => {
  const merged = [];
  for (const [start, finish] of [...spans].sort((a, b) => a[0] - b[0])) {
    const last = merged[merged.length - 1];
    if (last && start <= last[1] + gapMs) last[1] = Math.max(last[1], finish);
    else merged.push([start, finish]);
  }
  return merged;
};
