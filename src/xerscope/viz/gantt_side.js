// The column beside the chart: the task picked (its dates, its float, all its predecessors and successors),
// or the list of the relationships changed. It is part of the chart, so that it is there in full screen too.
// Put before gantt.js in the same module.
const CHANGE_MARKS = { added: "+ ", deleted: "✕ ", changed: "Δ " };
const CHANGES_MAX = 200; // changes listed: past it the update was rebuilt, the Changelog page has them all

// one task the picked one is linked to: its name, its dates, the relationship
function neighbourCard(neighbour, openTask) {
  const card = actionButton(null, () => openTask(neighbour.code), "neighbour" + (neighbour.isDriving ? " driving" : ""));
  card.title = neighbour.code + (neighbour.isDriving ? ": driving relationship" : "") + ". Click to pick this task.";
  card.disabled = !neighbour.isInUpdate; // a task of another project has no sheet
  const words = element("span", "words");
  words.append(element("span", "text", neighbour.name || neighbour.code), element("span", "names", neighbour.when));
  card.append(words, element("span", "relation", neighbour.relation));
  return card;
}

function neighbourList(title, neighbours, openTask) {
  const count = neighbours.length ? " · " + neighbours.length : "";
  const nodes = [element("h3", "side-title", title + count)];
  if (!neighbours.length) nodes.push(element("div", "empty", "No relationship."));
  return [...nodes, ...neighbours.map((neighbour) => neighbourCard(neighbour, openTask))];
}

// `task`: viz/task_sheet.py: task_sheet. `actions`: { openTask, trace, askLonger, showHistory, close }
function taskSheet(task, actions) {
  const top = element("div", "side-top");
  const close = actionButton("×", actions.close, "close");
  close.setAttribute("aria-label", "Close the task");
  top.append(element("span", "code", task.code), close);
  const nodes = [top, element("h2", null, task.name), element("div", null, task.when)];
  if (task.float) nodes.push(element("div", task.isNegative ? "late" : "names", task.float));
  const trace = actionButton("Open Trace Logic", actions.trace, "primary");
  trace.title = "The task between all its predecessors and its successors. A long press on a task of the chart does the same.";
  nodes.push(trace);
  nodes.push(actionButton("If this task lasts longer, below the chart", actions.askLonger, "secondary"));
  if (task.updates > 1) nodes.push(actionButton("History, " + task.updates + " updates", actions.showHistory, "secondary"));
  return [
    ...nodes,
    ...neighbourList("Predecessors", task.predecessors, actions.openTask),
    ...neighbourList("Successors", task.successors, actions.openTask),
  ];
}

// the sheet of a task just picked, until the page has read its relationships
function pendingSheet(row) {
  const wait = element("div", "names", "Reading its relationships…");
  wait.setAttribute("role", "status");
  return [element("div", "side-top code", row.code), element("h2", null, row.name), wait];
}

function changeCard(link, byId, onPick) {
  const successor = byId.get(link.to);
  const card = actionButton(null, () => onPick(link), "change " + link.change);
  card.append(
    element("span", "link-label " + link.change, CHANGE_MARKS[link.change] + link.label),
    element("span", "ends", byId.get(link.from).code + " → " + successor.code),
    element("span", "names", byId.get(link.from).name + " → " + successor.name),
  );
  const effects = [...link.notes];
  if (link.isOnPath) effects.unshift("on the longest path");
  if (successor.shift_wd) effects.unshift("successor's finish " + signedText(successor.shift_wd, "wd"));
  if (effects.length) card.append(element("span", "effects", effects.join(" · ")));
  return card;
}

function changeList(changedLinks, byId, since, onPick) {
  const ranked = [...changedLinks].sort((a, b) => b.isOnPath - a.isOnPath);
  const nodes = [element("div", "panel-title", "Relationships changed since " + (since || "–"))];
  nodes.push(...ranked.slice(0, CHANGES_MAX).map((link) => changeCard(link, byId, onPick)));
  if (!ranked.length) nodes.push(element("div", "empty", "No relationship changed between the tasks drawn."));
  if (ranked.length > CHANGES_MAX) nodes.push(element("div", "empty", ranked.length - CHANGES_MAX + " more on the Changelog page."));
  return nodes;
}
