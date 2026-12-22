// The logic explorer, a Streamlit component (app/ui.py: LOGIC_GRAPH) drawn from the data of
// viz/logic_graph.py: logic_graph_data. Schedule text (Activity IDs and names) comes from the XER
// file: it is only ever written with textContent, never parsed as HTML.
export default function (component) {
  "use strict";
  const payload = component.data;
  const { setTriggerValue } = component;
  const root = component.parentElement.querySelector("#logic");
  root.replaceChildren();
  root.style.setProperty("--deleted", payload.linkColours.deleted);
  const [CARD_W, CARD_H] = payload.card;
  const PAD_Y = 16; // the canvas's offset in the sheet (logic_graph.css), both sides
  const LOOP_ROOM = 56; // a link within one column loops outside the cards, with its label
  const MIN_FIT = 0.9; // "Fit" goes no smaller: the text stays readable and the view scrolls instead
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

  // --- toolbar and legend ----------------------------------------------------------------
  const toolbar = element("div", "toolbar");
  const button = (label, title, action) => {
    const node = place(element("button", "", label), { type: "button", title, "aria-label": title });
    node.addEventListener("click", action);
    toolbar.append(node);
  };
  const legend = element("div", "legend");
  const kinds = [["driving", "driving link"]];
  if (payload.since) kinds.push(["added", "added"], ["deleted", "deleted"], ["changed", "type or lag changed"]);
  for (const [kind, label] of kinds) {
    const item = element("span", kind);
    item.append(element("i"), element("span", "", label));
    legend.append(item);
  }

  // --- sheet -----------------------------------------------------------------------------
  const view = place(element("div", "view"), { tabindex: "0", role: "group", "aria-label": "Logic around the task" });
  const sheet = element("div", "sheet");
  const canvas = element("div", "canvas");
  const [width, height] = payload.size;
  const svg = place(element("svg:svg"), { width, height, "aria-hidden": "true" });
  const tip = element("div", "tip");
  sheet.append(canvas);
  view.append(sheet);
  canvas.append(svg);
  const headings = element("div", "headings");
  headings.style.width = width + "px";
  canvas.append(headings);
  for (const column of payload.columns) {
    const heading = element("div", "heading", column.title);
    if (column.hidden) heading.append(element("span", "", ` · ${column.hidden} more not drawn`));
    heading.style.left = column.x + "px";
    headings.append(heading);
  }

  // --- links -----------------------------------------------------------------------------
  const byCode = new Map(payload.nodes.map((node) => [node.code, node]));
  const hasLoop = payload.links.some((link) => byCode.get(link.from).x === byCode.get(link.to).x);
  const PAD_X = hasLoop ? 2 * LOOP_ROOM : 32;
  canvas.style.left = PAD_X / 2 + "px";
  const markers = element("svg:defs");
  for (const state of ["unchanged", "added", "deleted", "changed"]) {
    const marker = place(element("svg:marker"), {
      id: "end-" + state, viewBox: "0 0 8 8", refX: 7, refY: 4, markerWidth: 9, markerHeight: 9,
      markerUnits: "userSpaceOnUse", orient: "auto",
    });
    marker.append(place(element("svg:path", state), { d: "M0 0L8 4L0 8Z" }));
    markers.append(marker);
  }
  svg.append(markers);
  // a link leaves the predecessor on the side facing the successor; within one column it loops outside
  const ends = (from, to) => {
    const outside = from.level < 0 ? 0 : CARD_W;
    const fromX = from.x === to.x ? outside : from.x < to.x ? CARD_W : 0;
    const toX = from.x === to.x ? outside : from.x < to.x ? 0 : CARD_W;
    const pull = from.x === to.x ? (from.level < 0 ? [-46, -46] : [46, 46]) : from.x < to.x ? [64, -64] : [-64, 64];
    const start = [from.x + fromX, from.y + CARD_H / 2];
    const end = [to.x + toX, to.y + CARD_H / 2];
    return [start, [start[0] + pull[0], start[1]], [end[0] + pull[1], end[1]], end];
  };
  const pointAt = (points, t) => {
    const weights = [(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3];
    return [0, 1].map((axis) => points.reduce((sum, point, i) => sum + weights[i] * point[axis], 0));
  };
  const drawn = payload.links.map((link) => ({
    link,
    path: place(element("svg:path", `link ${link.state}${link.driving ? " driving" : ""}`), { "marker-end": `url(#end-${link.state})` }),
    label: element("svg:text", link.state, link.label),
  }));
  const route = ({ link, path, label }) => {
    const from = byCode.get(link.from), to = byCode.get(link.to);
    const points = ends(from, to);
    place(path, { d: `M${points[0]}C${points[1]} ${points[2]} ${points[3]}` });
    // nearer the card farther from the task: the links converge on the other end
    const outward = Math.abs(from.level) > Math.abs(to.level) ? 0.36 : 0.64;
    const [x, y] = pointAt(points, from.x === to.x ? 0.5 : outward);
    place(label, { x, y: y + 4 });
  };
  drawn.forEach(route);
  svg.append(...drawn.map((item) => item.path), ...drawn.map((item) => item.label));

  // --- cards -----------------------------------------------------------------------------
  const STATE_TEXT = { added: "Added", deleted: "Deleted", external: "Another project" };
  const linkLines = (code) => payload.links.filter((link) => link.from === code || link.to === code).map((link) => {
    const words = [link.label, link.driving ? "driving" : "", link.state === "unchanged" ? "" : link.state, link.drivingChange];
    return [`${link.from} → ${link.to}`, words.filter(Boolean).join(" · ")];
  });
  const card = (node) => {
    const box = element("button", `card ${node.state}${node.level === 0 ? " center" : ""}`);
    const opens = node.level !== 0 && node.state !== "deleted" && node.state !== "external";
    place(box, { type: "button", "aria-disabled": String(!opens) });
    box.style.cssText = `left: ${node.x}px; top: ${node.y}px; width: ${CARD_W}px; height: ${CARD_H}px;`;
    box.style.setProperty("--stripe", node.category in payload.palette ? `light-dark(${payload.palette[node.category]}, ${payload.darkPalette[node.category]})` : "transparent");
    const title = element("div");
    title.append(element("span", "code", node.code), element("span", "", " " + node.name));
    const lines = element("div", "lines");
    if (STATE_TEXT[node.state]) lines.append(element("span", node.state === "deleted" ? "loss" : "", STATE_TEXT[node.state]));
    else if (!node.changes.length) lines.append(element("span", "none", payload.since ? "No change" : ""));
    else {
      for (const change of node.changes.slice(0, node.lines)) lines.append(element("div", change.tone, change.text));
      const more = node.changes.length - node.lines;
      if (more > 0) lines.lastChild.append(element("span", "none", ` · +${more} more`));
    }
    // the stripe's meaning, for a screen reader: the rest of the card's name is its own text
    box.append(title, element("div", "facts", node.facts), lines, element("span", "unseen", node.category));
    if (opens) box.addEventListener("click", () => setTriggerValue("picked", "a:" + node.code));
    box.addEventListener("mouseenter", () => show(node, box));
    box.addEventListener("focus", () => { if (box.matches(":focus-visible")) show(node, box); });
    box.addEventListener("mouseleave", hide);
    box.addEventListener("blur", hide);
    canvas.append(box);
    return box;
  };

  // the tooltip: every change of the task with its values, then its links; the other links fade
  const show = (node, box) => {
    const rows = (lines) => {
      const table = element("table");
      for (const [first, second, tone] of lines) {
        const row = element("tr");
        row.append(element("td", tone, first), element("td", "quiet", second));
        table.append(row);
      }
      return table;
    };
    const facts = [node.status, node.category, node.facts].filter(Boolean).join(" · ");
    tip.replaceChildren(element("div", "title", `${node.code} ${node.name}`), element("div", "quiet", facts));
    if (node.changes.length) tip.append(rows(node.changes.map((change) => [change.text, change.detail, change.tone])));
    tip.append(rows(linkLines(node.code)));
    tip.style.display = "block";
    const at = box.getBoundingClientRect(), size = tip.getBoundingClientRect();
    tip.style.left = Math.max(8, Math.min(at.left, window.innerWidth - size.width - 8)) + "px";
    const below = at.bottom + 8;
    tip.style.top = (below + size.height < window.innerHeight ? below : Math.max(8, at.top - size.height - 8)) + "px";
    for (const { link, path } of drawn) path.classList.toggle("off", link.from !== node.code && link.to !== node.code);
  };
  const hide = () => {
    tip.style.display = "none";
    for (const { path } of drawn) path.classList.remove("off");
  };
  const boxes = new Map(payload.nodes.map((node) => [node, card(node)]));

  // --- scale and position ------------------------------------------------------------------
  let scale = 1;
  const rescale = (value) => {
    scale = Math.min(1.5, Math.max(0.4, value));
    canvas.style.transform = `scale(${scale})`;
    sheet.style.width = width * scale + PAD_X + "px";
    sheet.style.height = height * scale + PAD_Y + "px";
  };
  const task = payload.nodes.find((node) => node.level === 0);
  const taskLinks = drawn.filter(({ link }) => link.from === task.code || link.to === task.code);
  const placedY = task.y;
  // in a column taller than the view, the task and the headings follow the scroll: every link keeps an end in sight
  const follow = () => {
    const top = Math.max(0, (view.scrollTop - PAD_Y / 2) / scale), seen = view.clientHeight / scale;
    headings.style.transform = `translateY(${top}px)`;
    task.y = height <= seen ? placedY : Math.min(height - CARD_H, top + (seen - CARD_H) / 2);
    boxes.get(task).style.top = task.y + "px";
    taskLinks.forEach(route);
  };
  const centre = () => {
    view.scrollLeft = (task.x + CARD_W / 2) * scale + PAD_X / 2 - view.clientWidth / 2;
  };
  // the first neighbours at the top: the changed ones come first in their column
  const showFirst = () => {
    const neighbours = payload.nodes.filter((node) => Math.abs(node.level) === 1);
    const top = Math.min(placedY, ...neighbours.map((node) => node.y));
    view.scrollTop = (top - headings.offsetHeight) * scale;
  };
  const fit = () => {
    rescale(Math.max(MIN_FIT, Math.min(1, (view.clientWidth - PAD_X) / width)));
    centre();
    showFirst();
    follow();
  };
  const zoom = (factor) => {
    const middle = (view.scrollTop + view.clientHeight / 2) / scale;
    rescale(scale * factor);
    centre();
    view.scrollTop = middle * scale - view.clientHeight / 2;
    follow();
  };
  button("−", "Zoom out", () => zoom(1 / 1.2));
  button("Fit", "Fit the graph to the width", fit);
  button("+", "Zoom in", () => zoom(1.2));
  toolbar.append(legend);

  // dragging the background moves the view, as the scroll bars do
  view.addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "mouse" || event.button !== 0 || event.target.closest(".card")) return;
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
  view.addEventListener("scroll", () => { hide(); follow(); });
  window.addEventListener("scroll", hide, { passive: true, capture: true });

  view.style.maxHeight = "560px";
  root.append(toolbar, view, tip);
  fit();
  let lastWidth = view.clientWidth;
  const resized = new ResizeObserver(() => {
    if (view.clientWidth === lastWidth) return;
    lastWidth = view.clientWidth;
    fit();
  });
  resized.observe(view);
  return () => {
    resized.disconnect();
    window.removeEventListener("scroll", hide, { capture: true });
  };
}
