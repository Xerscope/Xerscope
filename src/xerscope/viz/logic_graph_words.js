// What each sign of Trace Logic means, in the planner's words: its tooltips. Put before logic_graph.js in the
// same module (viz/logic_graph.py: logic_graph_assets).
const RELATIONSHIPS = {
  FS: "Finish to Start: the successor starts once the predecessor has finished. The type P6 Check Schedule and the DCMA 14-Point Assessment expect on at least 90 % of the relationships.",
  SS: "Start to Start: the successor starts once the predecessor has started.",
  FF: "Finish to Finish: the successor finishes once the predecessor has finished.",
  SF: "Start to Finish: the successor finishes once the predecessor has started. Rare, and counted against the schedule by the DCMA 14-Point Assessment.",
};
const TRACE_HELP = {
  before: "Levels before: how many relationships are followed back from the task, one column per level. Level 1 holds all its predecessors, level 2 theirs.",
  after: "Levels after: how many relationships are followed forward from the task. 0 draws no successor.",
  history: "The task from update to update: its dates, its float and its relationships. On each card, one cell per update, full where the task changed.",
  card: "Click: trace this task.",
  float: "Total float (TF): how long the task can slip before it misses a date to hold (the project finish, its Must Finish By or a constraint), in working days of its calendar. Below 0, the task cannot meet a constraint or the finish date as scheduled.",
  dates: "Start to finish: actual dates where the task has them, else the dates P6 scheduled.",
  rest: "Remaining duration in working days, % complete as the update reports it, and the first level of the WBS.",
  finish: "Finish: the actual finish when the task is complete, else the finish P6 scheduled in that update.",
  variance: "Finish variance against the update before, in working days of the task's calendar. Negative: the finish went later, as P6 writes a variance.",
  remaining: "Remaining duration: the working days left to do in that update.",
  tf: "Total float in that update, in working days. A float that shrinks from update to update is used up by slippage.",
  path: "Longest path: the task carries P6's Longest Path flag in that update (it drives the project finish). Critical: it is critical by the project's critical path type without being on the longest path.",
  links: "Relationships of the task against the update before: + added, − deleted, Δ kept with another type or lag. Click a count for the list.",
};
const UPDATE_STATES = {
  absent: "the task is not in this update",
  first: "first update that holds the task",
  same: "no change against the update before",
  changed: "changed against the update before: a date, the remaining duration, the total float, the criticality or a relationship of the task",
};
// null: xerscope's CPM gives no flag, which is not "not driving"
const drivingText = (driving) => {
  if (driving === null) {
    return "Driving is not known: xerscope's CPM gives no flag for this relationship (the update cannot be scheduled, or the relationship is a level of effort's).";
  }
  return driving
    ? "Driving: it sets the successor's early dates (recalculated: the XER does not export P6's Driving flag)."
    : "Not driving: another relationship, a constraint or the status date sets the successor's dates.";
};
const relationshipHelp = (link) => {
  // types: [type, driving] of each relationship of the pair; tied twice, each says whether it drives
  const tiedTwice = link.types.length > 1;
  const sentences = link.types.flatMap(([type, driving]) =>
    tiedTwice ? [RELATIONSHIPS[type], drivingText(driving)] : [RELATIONSHIPS[type]]);
  const lines = [`${link.from} → ${link.to}`, ...sentences];
  if (/[+-]\d/.test(link.label)) {
    lines.push("With a lag (+) or a lead (−): time added to, or taken from, the relationship. DCMA 14-Point: no lead, lags on at most 5 % of the relationships.");
  }
  if (link.state === "changed") lines.push("Type or lag changed since the update compared with: before → after.");
  if (link.state === "added") lines.push("Added since the update compared with.");
  if (link.state === "deleted") lines.push("Deleted since the update compared with.");
  if (!tiedTwice) lines.push(drivingText(link.driving));
  if (link.drivingChange) lines.push("Since the update compared with: " + link.drivingChange + ".");
  return lines.filter(Boolean).join("\n");
};
