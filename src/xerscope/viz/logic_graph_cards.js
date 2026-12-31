// The cards of Trace Logic, the relationships between them and what their tooltips say. Put before
// logic_graph.js in the same module.
const STATE_TEXT = { added: "added", deleted: "deleted", external: "another project" };

const withTip = (node, help) => { node.dataset.tip = help; return node; };

// one cell per update of the series, full where the task changed against the update before
function updateCells(node, updates) {
  const cells = element("span", "strip");
  node.strip.forEach((state, index) => {
    cells.append(withTip(element("i", state), `Update ${updates[index]}: ${UPDATE_STATES[state]}.`));
  });
  return cells;
}

// a deleted task and one of another project are not tasks of the update shown
const canBeTraced = (node) => node.state !== "external" && node.state !== "deleted";

function taskCard(node, payload, onClick) {
  const [width, height] = payload.card;
  const isExternal = node.state === "external";
  const classes = ["card", node.state, node.level === 0 ? "center" : "", node.isOnPath ? "on-path" : ""];
  const card = actionButton(null, canBeTraced(node) ? onClick : () => {}, classes.filter(Boolean).join(" "));
  card.dataset.card = node.code;
  card.dataset.focus = "card:" + node.code;
  // not `disabled`: the card keeps the focus, which shows its tooltip (WCAG 2.2 SC 2.1.1)
  if (!canBeTraced(node)) card.setAttribute("aria-disabled", "true");
  placeAt(card, { left: node.x, top: node.y, width, height });
  const foot = element("div", "foot");
  foot.append(element("span", "code", node.code));
  if (STATE_TEXT[node.state]) foot.append(element("span", "state", STATE_TEXT[node.state]));
  if (!isExternal) foot.append(withTip(element("span", "float" + (node.isNegative ? " loss" : ""), node.float), TRACE_HELP.float));
  card.append(element("div", "name", node.name || node.code));
  if (!isExternal) card.append(withTip(element("div", "dates", node.dates), TRACE_HELP.dates));
  card.append(foot, updateCells(node, payload.updates));
  return card;
}

// --- the relationships: a curve, thick where it drives, and a pill with its type, its lag and its change

function arrowMarkers() {
  const markers = svgElement("defs");
  for (const state of ["unchanged", "added", "deleted", "changed"]) {
    const marker = svgElement("marker", "", {
      id: "end-" + state, viewBox: "0 0 8 8", refX: 7, refY: 4, markerWidth: 8, markerHeight: 8,
      markerUnits: "userSpaceOnUse", orient: "auto",
    });
    marker.append(svgElement("path", state, { d: "M0 0L8 4L0 8Z" }));
    markers.append(marker);
  }
  return markers;
}

const PULL_PX = 58, SAME_COLUMN_PULL_PX = 46; // how far a curve leaves a card before it turns

// The four points of a link's curve. `share` (0 to 1): where it enters the card, among the links that do.
function linkCurve(from, to, share, [cardWidth, cardHeight]) {
  const isSameColumn = from.x === to.x, isForward = from.x < to.x;
  const outside = from.level < 0 ? 0 : cardWidth; // two tasks of a column: round its outer side
  const fromX = isSameColumn ? outside : isForward ? cardWidth : 0;
  const toX = isSameColumn ? outside : isForward ? 0 : cardWidth;
  const side = from.level < 0 ? -SAME_COLUMN_PULL_PX : SAME_COLUMN_PULL_PX;
  const [leave, arrive] = isSameColumn ? [side, side] : isForward ? [PULL_PX, -PULL_PX] : [-PULL_PX, PULL_PX];
  const start = [from.x + fromX, from.y + cardHeight / 2];
  const end = [to.x + toX, to.y + cardHeight / 2 + (share - 0.5) * (cardHeight - 28)];
  return [start, [start[0] + leave, start[1]], [end[0] + arrive, end[1]], end];
}
const curvePoint = (points, t) => {
  const weights = [(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3];
  return [0, 1].map((axis) => points.reduce((sum, point, i) => sum + weights[i] * point[axis], 0));
};

// Where a link's pill stands: the middle of its curve, or, for a link that passes over other cards, the gap
// under the card at its far end. `nth`: how many pills that gap already holds.
function pillPlace(from, to, points, [cardWidth, cardHeight], nth) {
  const passesOverCards = Math.abs(to.x - from.x) > 2 * cardWidth;
  if (!passesOverCards) return curvePoint(points, 0.5);
  const far = farEnd(from, to);
  return [far.x + 24 + nth * PILL_STEP_PX, far.y + cardHeight + PILL_DROP_PX];
}
const PILL_STEP_PX = 60, PILL_DROP_PX = 7;
const farEnd = (from, to) => (Math.abs(to.level) > Math.abs(from.level) ? to : from);

// [{ link, path, pill }]: the links that enter a card are spread over its height, each arrow told from the next
function drawnLinks(payload, byCode) {
  const entering = new Map();
  for (const link of payload.links) entering.set(link.to, (entering.get(link.to) || 0) + 1);
  const arrived = new Map(), pillsUnder = new Map();
  return payload.links.map((link) => {
    const rank = (arrived.get(link.to) || 0) + 1;
    arrived.set(link.to, rank);
    const from = byCode.get(link.from), to = byCode.get(link.to);
    const points = linkCurve(from, to, rank / (entering.get(link.to) + 1), payload.card);
    const path = svgElement("path", `link ${link.state}${link.driving ? " driving" : ""}`, {
      d: `M${points[0]}C${points[1]} ${points[2]} ${points[3]}`, "marker-end": `url(#end-${link.state})`,
    });
    const pill = withTip(element("span", "pill " + link.state, link.label), relationshipHelp(link));
    pill.tabIndex = 0;
    const far = farEnd(from, to).code, nth = pillsUnder.get(far) || 0;
    pillsUnder.set(far, nth + 1);
    const [x, y] = pillPlace(from, to, points, payload.card, nth);
    placeAt(pill, { left: x, top: y });
    return { link, path, pill };
  });
}

// --- the tooltip: a card's facts, changes and links, or what a sign means

// what a card's list of links says of each: nothing of a link known not to drive
const drivingWord = (driving) => {
  if (driving === null) return "driving not known";
  return driving ? "driving" : "";
};

function tipTable(lines) {
  const table = element("table");
  for (const [first, second, tone] of lines) {
    const row = element("tr");
    row.append(element("td", tone, first), element("td", "quiet", second));
    table.append(row);
  }
  return table;
}
const linkLines = (code, links) => links.filter((link) => link.from === code || link.to === code).map((link) => {
  const words = [link.label, drivingWord(link.driving), link.state === "unchanged" ? "" : link.state, link.drivingChange];
  return [`${link.from} → ${link.to}`, words.filter(Boolean).join(" · ")];
});
function cardTip(node, payload) {
  const facts = [node.status, node.category, node.isOnPath ? "longest path" : "", node.facts].filter(Boolean).join(" · ");
  const parts = [element("div", "title", `${node.code} ${node.name}`), element("div", "quiet", facts)];
  if (node.rest) parts.push(element("div", "quiet", node.rest));
  if (payload.since) parts.push(element("div", "quiet", "Since " + payload.since + ":" + (node.changes.length ? "" : " no change")));
  if (node.changes.length) parts.push(tipTable(node.changes.map((change) => [change.text, change.detail, change.tone])));
  parts.push(tipTable(linkLines(node.code, payload.links)));
  if (node.level !== 0 && canBeTraced(node)) parts.push(element("div", "quiet", TRACE_HELP.card));
  return parts;
}

// one tooltip for the whole page of Trace Logic, shown under the pointer or the keyboard's focus. It takes the
// pointer (logic_graph.css) and `dismiss` closes it, until the pointer goes to another sign (WCAG 2.2 SC 1.4.13).
function tooltipOn(root, wordsOf) {
  const tip = element("div", "tip");
  tip.setAttribute("role", "tooltip");
  let shown = null, dismissed = null, timer = 0;
  const keep = () => clearTimeout(timer);
  const hide = () => {
    keep();
    tip.style.display = "none";
    shown = null;
  };
  const show = (marked) => {
    tip.replaceChildren(...wordsOf(marked));
    tip.style.display = "block";
    shown = marked;
    const at = marked.getBoundingClientRect(), size = tip.getBoundingClientRect();
    const above = at.top - size.height - 8;
    placeAt(tip, {
      left: Math.max(8, Math.min(at.left, window.innerWidth - size.width - 8)),
      top: above > 8 ? above : Math.min(window.innerHeight - size.height - 8, at.bottom + 8),
    });
  };
  const signAt = (node) => node.closest("[data-tip], [data-card]");
  root.addEventListener("mousemove", (event) => {
    keep();
    if (tip.contains(event.target)) return;
    const marked = signAt(event.target);
    if (marked !== dismissed) dismissed = null;
    if (marked === shown || (marked && marked === dismissed)) return;
    if (shown) timer = setTimeout(marked ? show : hide, TIP_REST_MS, marked);
    else if (marked) show(marked);
  });
  root.addEventListener("mouseleave", hide);
  root.addEventListener("focusin", (event) => {
    const marked = event.target.matches(":focus-visible") && signAt(event.target);
    if (marked) show(marked); else hide();
  });
  root.addEventListener("focusout", hide);
  tip.addEventListener("click", hide);
  // whether there was a tooltip to close
  const dismiss = () => {
    if (!shown || !tip.isConnected) return false;
    dismissed = shown;
    hide();
    return true;
  };
  return { tip, hide, dismiss };
}

// --- the task from update to update: one column per update, and the relationships behind a count
function historyOf(payload) {
  const table = element("table"), detail = withAttributes(element("div", "link-changes"), { "aria-live": "polite" });
  const columns = payload.byUpdate;
  const line = (label, help, cells) => {
    const row = element("tr");
    const head = withTip(withAttributes(element("th", "", label), { scope: "row", tabindex: "0" }), help);
    row.append(head, ...cells.map(([text, tone]) => element("td", tone, text)));
    table.append(row);
    return row;
  };
  const linksText = ([added, deleted, changed]) => {
    const parts = [added ? "+" + added : "", deleted ? "−" + deleted : "", changed ? "Δ" + changed : ""].filter(Boolean);
    return parts.join(" ") || "–";
  };
  line("Update", "The status date of each update that holds the task, oldest first.", columns.map((column) => [payload.updates[column.index], "head"]));
  line("Finish", TRACE_HELP.finish, columns.map((column) => [column.finish, ""]));
  line("Finish variance", TRACE_HELP.variance, columns.map((column) => [column.variance, column.tone]));
  line("Remaining", TRACE_HELP.remaining, columns.map((column) => [column.remaining, ""]));
  line("Total float", TRACE_HELP.tf, columns.map((column) => [column.float, column.isNegative ? "loss" : ""]));
  line("Path", TRACE_HELP.path, columns.map((column) => [column.path, column.path === "longest path" ? "on-path" : ""]));
  const relationships = line("Relationships", TRACE_HELP.links, columns.map(() => ["–", ""]));
  columns.forEach((column, at) => {
    if (!column.linkChanges.length) return;
    const count = actionButton(linksText(column.links), () => showChanges(count, column));
    const label = `${count.textContent}, relationships changed in the update of ${payload.updates[column.index]}`;
    relationships.cells[at + 1].replaceChildren(withAttributes(count, { "aria-expanded": "false", "aria-label": label }));
  });
  // a second click on the same count closes its list
  const showChanges = (count, column) => {
    const isOpening = count.getAttribute("aria-expanded") === "false";
    for (const other of relationships.querySelectorAll("button")) other.setAttribute("aria-expanded", "false");
    detail.replaceChildren();
    if (!isOpening) return;
    count.setAttribute("aria-expanded", "true");
    const lines = column.linkChanges.map((link) => [`${link.from} → ${link.to}`, `${link.label} · ${link.change}`]);
    detail.append(element("div", "quiet", `Relationships changed in the update of ${payload.updates[column.index]}`), tipTable(lines));
    detail.scrollIntoView({ block: "nearest" });
  };
  return [table, detail];
}
