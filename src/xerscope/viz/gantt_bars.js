// What the Gantt draws on the timeline for one row: the WBS summary, or the bar or the diamond of a task
// with its signs. Each fact has its own sign, so that a bar reads without its colour: the longest path is a
// line under the bar with a faint ground, a completed task is hatched, a negative float is a frame, the
// sequence of the task picked is the accent. Put before gantt.js in the same module.
//
// `chart` is what a row is drawn with: { pixelX, sequence, pathSpans, compareLabel, moved }.

const timeBox = (className, startMs, endMs, pixelX) => {
  const node = element("div", className);
  const left = pixelX(startMs);
  node.style.left = left + "px";
  node.style.width = Math.max(2, pixelX(endMs) - left) + "px";
  return node;
};
const isDated = (row) => row.startMs !== null && row.finishMs !== null;

const wbsMarks = (row, chart) => {
  const nodes = [];
  if (isDated(row)) {
    const summary = timeBox("summary", row.startMs, row.finishMs, chart.pixelX);
    const complete = element("i");
    complete.style.width = (row.pct || 0) + "%";
    summary.append(complete);
    nodes.push(chart.moved(summary, row));
  }
  for (const [startMs, finishMs] of chart.pathSpans.get(row.id) || []) {
    nodes.push(timeBox("path-span", startMs, finishMs, chart.pixelX));
  }
  return nodes;
};

const factClasses = (row, chart) => {
  const isComplete = row.category === "Complete";
  let facts = isComplete ? " complete" : "";
  if (!isComplete && row.float_d !== null && row.float_d < 0) facts += " neg";
  if (chart.sequence.has(row.id)) facts += " seq";
  return facts;
};

const milestoneMs = (row) => (row.milestone === "start" ? row.startMs : row.finishMs);

const milestoneMarks = (row, chart) => {
  const atMs = milestoneMs(row);
  if (atMs === null) return [];
  const nodes = [];
  if (row.path) {
    const under = element("div", "lp-line");
    under.style.left = chart.pixelX(atMs) - 7 + "px";
    under.style.width = "14px";
    nodes.push(under);
  }
  const diamond = element("div", "diamond" + factClasses(row, chart));
  diamond.style.left = chart.pixelX(atMs) + "px";
  nodes.push(chart.moved(diamond, row));
  return nodes;
};

const barMarks = (row, chart) => {
  const nodes = [];
  if (row.compareStartMs !== null && row.compareFinishMs !== null) {
    nodes.push(timeBox("outline", row.compareStartMs, row.compareFinishMs, chart.pixelX));
  }
  if (!isDated(row)) return nodes;
  if (row.path) {
    nodes.push(timeBox("lp-halo", row.startMs, row.finishMs, chart.pixelX), timeBox("lp-line", row.startMs, row.finishMs, chart.pixelX));
  }
  const bar = timeBox("bar" + factClasses(row, chart), row.startMs, row.finishMs, chart.pixelX);
  if (row.category !== "Complete") {
    const done = element("div", "done"); // the part done is full, what is left lighter
    done.style.width = (row.pct || 0) + "%";
    bar.append(done);
  }
  nodes.push(chart.moved(bar, row));
  return nodes;
};

// the finish variance against the update compared with, after the bar: negative is later, as in P6
const varianceTag = (row, chart) => {
  const endMs = row.milestone ? milestoneMs(row) : isDated(row) ? row.finishMs : null;
  if (endMs === null || !chart.compareLabel) return [];
  if (row.cmp_finish && !row.shift_wd) return [];
  const isLater = Boolean(row.cmp_finish) && row.shift_wd < 0;
  const tag = element("span", "tag" + (isLater ? " loss" : " gain"), row.cmp_finish ? signedText(row.shift_wd, "wd") : "new");
  tag.style.left = chart.pixelX(endMs) + (row.milestone ? 12 : 8) + "px";
  return [tag];
};

const timelineMarks = (row, chart) => {
  if (row.kind === "wbs") return wbsMarks(row, chart);
  const marks = row.milestone ? milestoneMarks(row, chart) : barMarks(row, chart);
  return [...marks, ...varianceTag(row, chart)];
};
