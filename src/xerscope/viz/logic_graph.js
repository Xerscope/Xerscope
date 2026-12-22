// Trace Logic, a Streamlit component (app/ui.py: LOGIC_GRAPH) drawn from the data of viz/logic_graph.py:
// logic_graph_data. A drawer at the foot of the page: the task picked in the Gantt between the layers of
// its predecessors and successors, and the task from update to update under the graph. A click on a card
// asks the Gantt to show that task (the "xerscope:zoom" event, read by gantt.js); only a click in the
// Gantt changes the task traced. Schedule text (Task IDs and names) comes from the XER file: it is only
// ever written with textContent, never parsed as HTML.
export default function (component) {
  "use strict";
  const payload = component.data;
  const { setTriggerValue } = component;
  const host = component.parentElement;
  const root = host.querySelector("#logic");
  root.replaceChildren();
  root.style.setProperty("--deleted", payload.linkColours.deleted);
  root.style.setProperty("--changed", payload.linkColours.changed);
  const [CARD_W, CARD_H] = payload.card;
  const PAD = 18; // round the graph, in the sheet
  const BOX_PAD = 10; // a layer's box round its cards
  const MIN_PX = 190, CLOSED_PX = 40; // the drawer's height: the least it is dragged to, and closed
  const SVG = "http://www.w3.org/2000/svg";

  const element = (tag, className, text) => {
    const node = tag.startsWith("svg:") ? document.createElementNS(SVG, tag.slice(4)) : document.createElement(tag);
    if (className) node.setAttribute("class", className);
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const place = (node, attributes) => {
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    return node;
  };
  // what the viewer set stays for the next visit: the drawer's height and whether a card moves the Gantt.
  // Display preferences only, never a value of the schedule.
  const remembered = (name, fallback) => {
    try { return window.localStorage.getItem("xerscope." + name) ?? fallback; } catch { return fallback; }
  };
  const remember = (name, value) => {
    try { window.localStorage.setItem("xerscope." + name, String(value)); } catch { /* private browsing: not kept */ }
  };

  // --- what each sign means, in the planner's words: the tooltips --------------------------
  const RELATIONSHIPS = {
    FS: "Finish to Start: the successor starts once the predecessor has finished. The type P6 Check Schedule and the DCMA 14-Point Assessment expect on at least 90 % of the relationships.",
    SS: "Start to Start: the successor starts once the predecessor has started.",
    FF: "Finish to Finish: the successor finishes once the predecessor has finished.",
    SF: "Start to Finish: the successor finishes once the predecessor has started. Rare, and counted against the schedule by the DCMA 14-Point Assessment.",
  };
  const HELP = {
    before: "Layers before: how many relationships are followed back from the task, one box per layer. Layer 1 holds its predecessors, layer 2 theirs.",
    after: "Layers after: how many relationships are followed forward from the task. 0 draws no successor.",
    zoom: "On: a click on a card moves the Gantt to that task and its direct neighbours. The task traced here does not change: only a click in the Gantt changes it.",
    float: "Total float (TF): how long the task can slip without moving the project finish, in working days of its calendar. Below 0, the task cannot meet a constraint or the finish date as scheduled.",
    dates: "Start → finish: actual dates where the task has them, else the dates P6 scheduled.",
    rest: "Remaining duration in working days, % complete as the update reports it, and the first level of the WBS.",
    finish: "Finish: the actual finish when the task is complete, else the finish P6 scheduled in that update.",
    variance: "Finish variance against the update before, in working days of the task's calendar. Negative: the finish went later, as P6 writes a variance.",
    remaining: "Remaining duration: the working days left to do in that update.",
    tf: "Total float in that update, in working days. A float that shrinks from update to update is used up by slippage.",
    path: "Longest path: the task carries P6's Longest Path flag in that update (it drives the project finish). Critical: it is critical by the project's critical path type without being on the longest path.",
    links: "Relationships of the task against the update before: + added, − deleted, Δ kept with another lag.",
  };
  const STRIP = {
    absent: "the task is not in this update",
    first: "first update that holds the task",
    same: "no change against the update before",
    changed: "changed against the update before: a date, the remaining duration, the total float, the criticality or a relationship of the task",
  };
  const relationshipHelp = (link) => {
    const type = (link.label.match(/(FS|SS|FF|SF)(?!.*(FS|SS|FF|SF))/) || [""])[0];
    const lines = [`${link.from} → ${link.to}`, RELATIONSHIPS[type] || ""];
    if (/[+-]\d/.test(link.label)) {
      lines.push("With a lag (+) or a lead (−): time added to, or taken from, the relationship. DCMA 14-Point: no lead, lags on at most 5 % of the relationships.");
    }
    if (link.state === "changed") lines.push("Type or lag changed since the update compared with: before → after.");
    if (link.state === "added") lines.push("Added since the update compared with.");
    if (link.state === "deleted") lines.push("Deleted since the update compared with.");
    lines.push(link.driving
      ? "Driving: it sets the successor's early dates (recalculated: the XER does not export P6's Driving flag)."
      : "Not driving: another relationship, a constraint or the status date sets the successor's dates.");
    if (link.drivingChange) lines.push("Since the update compared with: " + link.drivingChange + ".");
    return lines.filter(Boolean).join("\n");
  };

  // --- the drawer ---------------------------------------------------------------------------
  // host.xsDrawer: "open", "closed" or "full". Full is a state of the page, not the browser's full
  // screen: the bar that leaves it stays on screen, and Esc steps down (full, open, closed).
  // On a small screen it opens folded, the Gantt keeping the height: its bar says which task is traced.
  const isSmall = () => window.innerWidth < 700 || window.innerHeight < 620;
  if (!host.xsDrawer) host.xsDrawer = isSmall() ? "closed" : "open";
  let heightPx = Number(remembered("trace.height", 420)) || 420;
  let isZooming = remembered("trace.zoom", "1") === "1";
  const drawer = place(element("section", "drawer"), { "aria-label": "Trace Logic" });
  const handle = place(element("div", "handle"), {
    role: "separator", tabindex: "0", "aria-orientation": "horizontal", "aria-label": "Height of the Trace Logic drawer",
    title: "Drag to set the height (kept for the next visit); the arrow keys do the same",
  });
  const bar = element("div", "bar");
  const body = element("div", "body");
  drawer.append(handle, bar, body);

  const task = payload.nodes.find((node) => node.level === 0);
  const heading = element("div", "heading");
  heading.append(element("span", "label", "Trace Logic"), element("span", "code", task.code), element("span", "name", task.name));
  const button = (label, help, action) => {
    const node = place(element("button", "", label), { type: "button", title: help });
    if (label.length === 1) node.setAttribute("aria-label", help); // "−" and "+": the name is what they do
    node.addEventListener("click", action);
    return node;
  };
  const [layersBefore, layersAfter] = payload.layers;
  const stepper = (label, help, value, least, send) => {
    const group = place(element("span", "stepper"), { role: "group", "aria-label": label, title: help });
    const less = button("−", label + ": one less", () => send(value - 1));
    const more = button("+", label + ": one more", () => send(value + 1));
    less.disabled = value <= least;
    more.disabled = value >= payload.maxLayers;
    group.append(element("span", "label", label), less, element("b", "", value), more);
    return group;
  };
  const zoomSwitch = button("Zoom Gantt", HELP.zoom, () => {
    isZooming = !isZooming;
    remember("trace.zoom", isZooming ? "1" : "0");
    zoomSwitch.setAttribute("aria-pressed", String(isZooming));
  });
  zoomSwitch.className = "switch";
  zoomSwitch.setAttribute("aria-pressed", String(isZooming));
  const legend = element("span", "legend");
  const kinds = [["driving", "driving"]];
  if (payload.since) kinds.push(["added", "added"], ["deleted", "deleted"], ["changed", "type or lag changed"]);
  for (const [kind, label] of kinds) {
    const item = element("span", kind);
    item.append(element("i"), element("span", "", label));
    legend.append(item);
  }
  const foldButton = button("", "", () => setState(host.xsDrawer === "closed" ? "open" : "closed"));
  const fullButton = button("", "", () => setState(host.xsDrawer === "full" ? "open" : "full"));
  bar.append(
    heading,
    stepper("Layers before", HELP.before, layersBefore, 1, (count) => setTriggerValue("layers", [count, layersAfter])),
    stepper("after", HELP.after, layersAfter, 0, (count) => setTriggerValue("layers", [layersBefore, count])),
    zoomSwitch, legend, foldButton, fullButton,
  );

  // the drawer stands over the foot of the page, as wide as the page's main part; the element in the
  // page keeps its height, so that the page scrolls to its last row above the drawer
  const mainPart = () => document.querySelector('[data-testid="stMain"]');
  const applyState = () => {
    const state = host.xsDrawer;
    const mostPx = isSmall() ? window.innerHeight * 0.55 : window.innerHeight - 80;
    const shownPx = state === "closed" ? CLOSED_PX : Math.min(heightPx, mostPx);
    drawer.className = "drawer " + state;
    drawer.style.height = state === "full" ? "" : shownPx + "px";
    root.style.height = (state === "full" ? CLOSED_PX : shownPx) + "px";
    const main = mainPart();
    const left = main && state !== "full" ? Math.max(0, main.getBoundingClientRect().left) : 0;
    drawer.style.left = left + "px";
    foldButton.replaceChildren(element("span", "", state === "closed" ? "Open" : "Close"));
    foldButton.title = state === "closed" ? "Open the drawer" : "Fold the drawer to its bar; Esc does the same";
    fullButton.replaceChildren(element("span", "", state === "full" ? "Reduce" : "Full screen"));
    fullButton.title = state === "full" ? "Back to the drawer; Esc does the same" : "The drawer over the whole page";
    fullButton.setAttribute("aria-pressed", String(state === "full"));
    handle.style.display = state === "open" ? "" : "none";
    // the Gantt (gantt.js) keeps to the room above the drawer
    document.documentElement.dataset.xerscopeDrawer = String(state === "full" ? CLOSED_PX : shownPx);
    window.dispatchEvent(new Event("xerscope:drawer"));
  };
  const setState = (state) => {
    host.xsDrawer = state;
    applyState();
    if (state !== "closed") fit();
  };
  const setHeight = (px) => {
    heightPx = Math.round(Math.max(MIN_PX, Math.min(window.innerHeight - 80, px)));
    remember("trace.height", heightPx);
    applyState();
  };
  handle.addEventListener("pointerdown", (event) => {
    handle.setPointerCapture(event.pointerId);
    drawer.classList.add("dragging");
    const move = (next) => setHeight(window.innerHeight - next.clientY);
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", () => {
      handle.removeEventListener("pointermove", move);
      drawer.classList.remove("dragging");
    }, { once: true });
  });
  handle.addEventListener("keydown", (event) => {
    if (event.key === "ArrowUp") setHeight(heightPx + 40);
    if (event.key === "ArrowDown") setHeight(heightPx - 40);
  });
  const onKey = (event) => {
    if (event.key !== "Escape" || host.xsDrawer === "closed") return;
    setState(host.xsDrawer === "full" ? "open" : "closed");
  };
  // one listener per page, whatever the number of times the component is drawn again
  const listen = (name, type, listener) => {
    if (host[name]) window.removeEventListener(type, host[name]);
    host[name] = listener;
    window.addEventListener(type, listener);
  };
  listen("xsDrawerKey", "keydown", onKey);

  // --- the graph: one box per layer -----------------------------------------------------------
  const view = place(element("div", "view"), { tabindex: "0", role: "group", "aria-label": "Logic around the task" });
  const sheet = element("div", "sheet");
  const canvas = element("div", "canvas");
  const [width, height] = payload.size;
  const svg = place(element("svg:svg"), { width, height, "aria-hidden": "true" });
  const tip = place(element("div", "tip"), { role: "tooltip" });
  sheet.append(canvas);
  view.append(sheet);
  for (const column of payload.columns) {
    const box = element("div", "layer");
    box.style.cssText = `left: ${column.x - BOX_PAD}px; width: ${CARD_W + 2 * BOX_PAD}px; height: ${height + BOX_PAD}px;`;
    const title = element("div", "layer-title", column.title);
    if (column.hidden) title.append(element("span", "", ` · ${column.hidden} more not drawn`));
    box.append(title);
    canvas.append(box);
  }
  canvas.append(svg);

  const byCode = new Map(payload.nodes.map((node) => [node.code, node]));
  const markers = element("svg:defs");
  for (const state of ["unchanged", "added", "deleted", "changed"]) {
    const marker = place(element("svg:marker"), {
      id: "end-" + state, viewBox: "0 0 8 8", refX: 7, refY: 4, markerWidth: 8, markerHeight: 8,
      markerUnits: "userSpaceOnUse", orient: "auto",
    });
    marker.append(place(element("svg:path", state), { d: "M0 0L8 4L0 8Z" }));
    markers.append(marker);
  }
  svg.append(markers);
  // the links that enter a card are spread over its height, so that each arrow is told from the next
  const entering = new Map();
  for (const link of payload.links) entering.set(link.to, (entering.get(link.to) || 0) + 1);
  const arrived = new Map();
  const ends = (link) => {
    const from = byCode.get(link.from), to = byCode.get(link.to);
    const rank = arrived.get(link.to) || 0;
    arrived.set(link.to, rank + 1);
    const spread = ((rank + 1) / (entering.get(link.to) + 1) - 0.5) * (CARD_H - 28);
    const isSame = from.x === to.x;
    const outside = from.level < 0 ? 0 : CARD_W;
    const fromX = isSame ? outside : from.x < to.x ? CARD_W : 0;
    const toX = isSame ? outside : from.x < to.x ? 0 : CARD_W;
    const pull = isSame ? (from.level < 0 ? [-46, -46] : [46, 46]) : from.x < to.x ? [58, -58] : [-58, 58];
    const start = [from.x + fromX, from.y + CARD_H / 2];
    const end = [to.x + toX, to.y + CARD_H / 2 + spread];
    return [start, [start[0] + pull[0], start[1]], [end[0] + pull[1], end[1]], end];
  };
  const pointAt = (points, t) => {
    const weights = [(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3];
    return [0, 1].map((axis) => points.reduce((sum, point, i) => sum + weights[i] * point[axis], 0));
  };
  // each relationship: its line, thick where it drives, and a pill with its type, its lag and its change
  const drawn = payload.links.map((link) => {
    const points = ends(link);
    const path = place(element("svg:path", `link ${link.state}${link.driving ? " driving" : ""}`), {
      d: `M${points[0]}C${points[1]} ${points[2]} ${points[3]}`, "marker-end": `url(#end-${link.state})`,
    });
    const pill = place(element("span", "pill " + link.state, link.label), { tabindex: "0" });
    pill.dataset.tip = relationshipHelp(link);
    const [x, y] = pointAt(points, 0.5);
    pill.style.left = x + "px";
    pill.style.top = y + "px";
    return { link, path, pill };
  });
  svg.append(...drawn.map((item) => item.path));

  const STATE_TEXT = { added: "added", deleted: "deleted", external: "another project" };
  const linkLines = (code) => payload.links.filter((link) => link.from === code || link.to === code).map((link) => {
    const words = [link.label, link.driving ? "driving" : "", link.state === "unchanged" ? "" : link.state, link.drivingChange];
    return [`${link.from} → ${link.to}`, words.filter(Boolean).join(" · ")];
  });
  const withTip = (node, help) => { node.dataset.tip = help; return node; };
  const strip = (node) => {
    const cells = element("span", "strip");
    node.strip.forEach((state, index) => {
      cells.append(withTip(element("i", state), `Update ${payload.updates[index]}: ${STRIP[state]}.`));
    });
    return cells;
  };
  let zoomed = null;
  const card = (node) => {
    const isTask = node.level === 0;
    const box = place(element("button", `card ${node.state}${isTask ? " center" : ""}${node.isOnPath ? " on-path" : ""}`), { type: "button" });
    box.style.cssText = `left: ${node.x}px; top: ${node.y}px; width: ${CARD_W}px; height: ${CARD_H}px;`;
    const top = element("div", "top");
    top.append(element("span", "code", node.code));
    if (STATE_TEXT[node.state]) top.append(element("span", "state " + node.state, STATE_TEXT[node.state]));
    if (node.state !== "external") top.append(withTip(element("span", "float" + (node.isNegative ? " loss" : ""), node.float), HELP.float));
    box.append(top, element("div", "name", node.name || "–"));
    if (node.state !== "external") {
      box.append(withTip(element("div", "dates", node.dates), HELP.dates), withTip(element("div", "rest", node.rest), HELP.rest), strip(node));
    }
    box.addEventListener("click", () => {
      if (zoomed) zoomed.classList.remove("zoomed");
      zoomed = box;
      box.classList.add("zoomed");
      if (!isZooming || node.state === "deleted" || node.state === "external") return;
      const around = payload.links.filter((link) => link.from === node.code || link.to === node.code)
        .flatMap((link) => [link.from, link.to]);
      window.dispatchEvent(new CustomEvent("xerscope:zoom", { detail: { code: node.code, around: [...new Set(around)] } }));
    });
    box.addEventListener("mouseenter", () => lightLinks(node.code));
    box.addEventListener("mouseleave", () => lightLinks(null));
    box.dataset.card = node.code;
    canvas.append(box);
    return box;
  };
  const lightLinks = (code) => {
    for (const { link, path } of drawn) path.classList.toggle("off", code !== null && link.from !== code && link.to !== code);
  };
  payload.nodes.forEach(card);
  canvas.append(...drawn.map((item) => item.pill));

  // --- the tooltip: a card's changes and links, or what a sign means ------------------------------
  const cardTip = (node) => {
    const rows = (lines) => {
      const table = element("table");
      for (const [first, second, tone] of lines) {
        const row = element("tr");
        row.append(element("td", tone, first), element("td", "quiet", second));
        table.append(row);
      }
      return table;
    };
    const facts = [node.status, node.category, node.isOnPath ? "longest path" : "", node.facts].filter(Boolean).join(" · ");
    const parts = [element("div", "title", `${node.code} ${node.name}`), element("div", "quiet", facts)];
    if (payload.since) parts.push(element("div", "quiet", "Since " + payload.since + ":" + (node.changes.length ? "" : " no change")));
    if (node.changes.length) parts.push(rows(node.changes.map((change) => [change.text, change.detail, change.tone])));
    parts.push(rows(linkLines(node.code)));
    return parts;
  };
  const showTip = (target) => {
    const marked = target.closest("[data-tip]");
    const box = target.closest("[data-card]");
    if (!marked && !box) { tip.style.display = "none"; return; }
    if (marked) tip.replaceChildren(...marked.dataset.tip.split("\n").map((line) => element("div", "", line)));
    else tip.replaceChildren(...cardTip(byCode.get(box.dataset.card)));
    tip.style.display = "block";
    const at = (marked || box).getBoundingClientRect(), size = tip.getBoundingClientRect();
    tip.style.left = Math.max(8, Math.min(at.left, window.innerWidth - size.width - 8)) + "px";
    const above = at.top - size.height - 8;
    tip.style.top = (above > 8 ? above : Math.min(window.innerHeight - size.height - 8, at.bottom + 8)) + "px";
  };
  const hideTip = () => { tip.style.display = "none"; };
  drawer.addEventListener("mouseover", (event) => showTip(event.target));
  drawer.addEventListener("mouseleave", hideTip);
  drawer.addEventListener("focusin", (event) => { if (event.target.matches(":focus-visible")) showTip(event.target); });
  drawer.addEventListener("focusout", hideTip);

  // --- the task from update to update, under the graph: one column per update ---------------------
  const byUpdate = element("div", "by-update");
  if (payload.byUpdate.length) {
    const table = element("table");
    const line = (label, help, cells) => {
      const row = element("tr");
      row.append(withTip(place(element("th", "", label), { scope: "row", tabindex: "0" }), help));
      for (const [text, tone] of cells) row.append(element("td", tone, text));
      table.append(row);
    };
    const columns = payload.byUpdate;
    const linksText = ([added, deleted, changed]) => {
      const parts = [added ? "+" + added : "", deleted ? "−" + deleted : "", changed ? "Δ" + changed : ""].filter(Boolean);
      return parts.join(" ") || "–";
    };
    line("Update", "The status date of each update that holds the task, oldest first.", columns.map((column) => [payload.updates[column.index], "head"]));
    line("Finish", HELP.finish, columns.map((column) => [column.finish, ""]));
    line("Finish variance", HELP.variance, columns.map((column) => [column.variance, column.tone]));
    line("Remaining", HELP.remaining, columns.map((column) => [column.remaining, ""]));
    line("Total float", HELP.tf, columns.map((column) => [column.float, column.isNegative ? "loss" : ""]));
    line("Path", HELP.path, columns.map((column) => [column.path, column.path === "longest path" ? "on-path" : ""]));
    line("Relationships", HELP.links, columns.map((column) => [linksText(column.links), ""]));
    byUpdate.append(table);
  }
  body.append(view, byUpdate);

  // --- position ---------------------------------------------------------------------------------
  // the graph keeps its size (the text stays readable) and scrolls: the task is brought to the middle
  const fit = () => {
    sheet.style.width = width + 2 * PAD + "px";
    sheet.style.height = height + PAD + "px";
    view.scrollLeft = task.x + CARD_W / 2 + PAD - view.clientWidth / 2;
    view.scrollTop = Math.max(0, task.y + CARD_H / 2 - view.clientHeight / 2);
  };
  // dragging the background moves the view, as the scroll bars do
  view.addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "mouse" || event.button !== 0 || event.target.closest(".card, .pill")) return;
    const from = [event.clientX + view.scrollLeft, event.clientY + view.scrollTop];
    const move = (next) => {
      view.scrollLeft = from[0] - next.clientX;
      view.scrollTop = from[1] - next.clientY;
    };
    view.classList.add("drag");
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", () => {
      window.removeEventListener("pointermove", move);
      view.classList.remove("drag");
    }, { once: true });
  });
  view.addEventListener("scroll", hideTip);

  root.append(drawer, tip);
  applyState();
  fit();
  const resized = new ResizeObserver(applyState);
  if (mainPart()) resized.observe(mainPart());
  listen("xsDrawerResize", "resize", applyState);
  return () => {
    resized.disconnect();
    document.documentElement.dataset.xerscopeDrawer = "0";
    window.dispatchEvent(new Event("xerscope:drawer"));
    window.removeEventListener("resize", applyState);
    window.removeEventListener("keydown", onKey);
  };
}
