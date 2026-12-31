// Trace Logic, a Streamlit component (app/base/ui.py: LOGIC_GRAPH) drawn from the data of viz/logic_graph.py:
// logic_graph_data. It takes the whole page (page_cover.js) when the Gantt asks for it (trace_request.js):
// the task between the levels of its predecessors and successors. A click on a card traces that task: the page
// picks it, in the Gantt too, and sends its data. Schedule text (Task IDs and names) comes from the XER file:
// it is only ever written with textContent, never parsed as HTML.
export default function (component) {
  "use strict";
  const payload = component.data;
  const { setTriggerValue } = component;
  // kept on the host from one drawing to the next: xsOpen, whether it covers the page; xsHistory, whether the
  // task's updates are shown; xsPlace, where the sheet stands, and for which task
  const host = component.parentElement;
  const root = host.querySelector("#logic_graph");
  const dialog = host.querySelector("dialog.cover");
  root.style.setProperty("--deleted", payload.linkColours.deleted);
  root.style.setProperty("--changed", payload.linkColours.changed);
  const [CARD_W, CARD_H] = payload.card;
  const BOX_PAD = 10; // a level's box round its cards
  const OPENING_SCALE = 0.6; // under it the cards are not read: the task is centred instead of all in view
  const task = payload.nodes.find((node) => node.level === 0);
  const byCode = new Map(payload.nodes.map((node) => [node.code, node]));

  // --- the bar: back, the task, the levels, its history ----------------------------------------
  const button = (label, help, action, focusName) => {
    const node = actionButton(label, action);
    node.title = help;
    node.dataset.focus = focusName; // the keyboard finds its place again once the data are drawn anew
    if (label.length === 1) node.setAttribute("aria-label", help); // "−" and "+": the name is what they do
    return node;
  };
  const [levelsBefore, levelsAfter] = payload.layers;
  const stepper = (label, help, value, least, send) => {
    const group = withAttributes(element("span", "stepper"), { role: "group", "aria-label": "Levels " + label, title: help });
    const less = button("−", `Levels ${label}: one less`, () => send(value - 1), label + " less");
    const more = button("+", `Levels ${label}: one more`, () => send(value + 1), label + " more");
    less.disabled = value <= least;
    more.disabled = value >= payload.maxLayers;
    group.append(element("span", "label", label), less, element("b", "", value), more);
    return group;
  };
  const topBar = () => {
    const bar = element("header", "bar");
    const back = button("Back to the Gantt", "Gives the page back. Esc does the same.", close, "back");
    const heading = element("h2", "heading", task.name || task.code);
    const previous = button("Previous task", payload.previous ? "Back to " + payload.previous : "No task was traced before this one", () => setTriggerValue("back", true), "previous");
    previous.disabled = !payload.previous;
    const levels = element("span", "levels");
    levels.append(
      element("span", "", "Levels"),
      stepper("before", TRACE_HELP.before, levelsBefore, 1, (count) => setTriggerValue("layers", [count, levelsAfter])),
      stepper("after", TRACE_HELP.after, levelsAfter, 0, (count) => setTriggerValue("layers", [levelsBefore, count])),
    );
    bar.append(back, heading, element("span", "code", task.code), element("span", "gap"), previous, levels);
    if (payload.byUpdate.length) {
      const history = button(`History, ${payload.byUpdate.length} updates`, TRACE_HELP.history, () => showHistory(!host.xsHistory), "history");
      history.classList.add("history-button");
      bar.append(history);
    }
    return bar;
  };
  const showHistory = (isShown) => {
    host.xsHistory = isShown;
    root.classList.toggle("with-history", isShown);
    const toggle = root.querySelector(".history-button");
    if (toggle) toggle.setAttribute("aria-pressed", String(isShown));
  };

  let dismissTip = () => false; // the tooltip of the drawing in the page (tooltipOn)
  // Esc closes the tooltip first: Trace Logic, which the browser would close, waits for the next one
  const onEscape = (event) => { if (event.key === "Escape" && dismissTip()) event.preventDefault(); };

  // --- the sheet: one box per level, the cards, the relationships -------------------------------------
  const drawSheet = () => {
    const [width, height] = payload.size;
    const sheet = element("div", "sheet");
    const titles = payload.columns.map((column) => {
      const box = element("div", "layer");
      placeAt(box, { left: column.x - BOX_PAD, width: column.width + 2 * BOX_PAD, height: height + BOX_PAD });
      const title = element("div", "layer-title", column.title);
      box.append(title);
      sheet.append(box);
      return title;
    });
    const links = drawnLinks(payload, byCode);
    const svg = svgElement("svg", "", { width, height, "aria-hidden": "true" });
    svg.append(arrowMarkers(), ...links.map((item) => item.path));
    const lightLinks = (code) => {
      for (const { link, path } of links) path.classList.toggle("off", code !== null && link.from !== code && link.to !== code);
    };
    const cards = payload.nodes.map((node) => {
      const card = taskCard(node, payload, () => { if (node.level !== 0) setTriggerValue("traced", node.code); });
      card.addEventListener("mouseenter", () => lightLinks(node.code));
      card.addEventListener("mouseleave", () => lightLinks(null));
      return card;
    });
    sheet.append(svg, ...cards, ...links.map((item) => item.pill));
    return { sheet, titles, box: { x: -2 * BOX_PAD, y: -BOX_PAD, width: width + 4 * BOX_PAD, height: height + 3 * BOX_PAD } };
  };

  // where the sheet stands: all of it in view at first, else its task in the middle; levels added or taken off
  // leave the task where the viewer had it; another task comes to the middle at the same scale
  const placeSheet = (mover, box) => {
    const before = host.xsPlace;
    const taskBox = { x: task.x, y: task.y, width: CARD_W, height: CARD_H };
    if (before.code === task.code) {
      before.x += (before.taskX - task.x) * before.scale;
      before.y += (before.taskY - task.y) * before.scale;
      mover.apply();
    } else if (before.code) mover.centreOn(taskBox);
    else if (mover.scaleToFit(box) >= OPENING_SCALE) mover.fit(box);
    else mover.centreOn(taskBox);
    Object.assign(before, { code: task.code, taskX: task.x, taskY: task.y });
  };

  const LINE_NAMES = [
    ["driving", "driving"], ["unchanged", "not driving"], ["unknown", "driving not known"],
    ["added", "added"], ["deleted", "deleted"], ["changed", "type or lag changed"],
  ];
  // the lines of one link the legend names: "unknown" has the thin line of "not driving", said apart
  const lineKinds = ({ state, driving }) => {
    if (driving === null) return [state === "unchanged" ? "unknown" : state, "unknown"];
    return [state, driving ? "driving" : ""];
  };
  // [sign, what it does, the way the sheet slides]: "Move left" brings into view what lies on the left
  const MOVES = [["←", "Move left", 1, 0], ["↑", "Move up", 0, 1], ["↓", "Move down", 0, -1], ["→", "Move right", -1, 0]];
  const footer = (mover, box) => {
    const foot = element("footer", "foot-bar");
    const legend = element("span", "legend");
    const drawn = new Set(payload.links.flatMap(lineKinds));
    for (const [kind, label] of LINE_NAMES) {
      if (!drawn.has(kind)) continue;
      const item = element("span", kind);
      item.append(element("i"), element("span", "", label));
      legend.append(item);
    }
    const fitButton = button("Fit", "All of the logic in view", () => mover.fit(box), "fit");
    foot.append(
      element("span", "hint", "Drag anywhere to move. Wheel to zoom. Click a card to trace it."), legend, element("span", "gap"),
      ...MOVES.map(([sign, help, x, y]) => button(sign, help, () => mover.moveHalfView(x, y), help)),
      button("−", "Zoom out", () => mover.zoomBy(1 / ZOOM_STEP), "zoom out"),
      button("+", "Zoom in", () => mover.zoomBy(ZOOM_STEP), "zoom in"), fitButton,
    );
    return foot;
  };

  const draw = () => {
    const focused = root.getRootNode().activeElement;
    const focusName = focused && focused.dataset.focus;
    if (!host.xsPlace) host.xsPlace = { x: 0, y: 0, scale: 1 };
    const { sheet, titles, box } = drawSheet();
    const view = withAttributes(element("div", "view"), {
      tabindex: "0", role: "group", "aria-label": "Logic around the task: arrow keys move it, + and − zoom",
    });
    view.append(sheet);
    const page = element("div", "page"); // new at each drawing, with its listeners
    const { tip, hide, dismiss } = tooltipOn(page, (marked) => (marked.dataset.tip
      ? marked.dataset.tip.split("\n").map((line) => element("div", "", line))
      : cardTip(byCode.get(marked.dataset.card), payload)));
    dismissTip = dismiss;
    // the title of a level stays in sight when its cards go past the top
    const mover = panZoom(view, sheet, host.xsPlace, ({ y, scale }) => {
      hide();
      for (const title of titles) title.style.top = Math.max(0, -y / scale) + "px";
    });
    wheelThrough(tip, hide, (under, event) => {
      if (!view.contains(under)) return false;
      mover.zoomAtPointer(event);
      return true;
    });
    const history = element("div", "by-update");
    if (payload.byUpdate.length) history.append(...historyOf(payload));
    page.append(topBar(), view, history, footer(mover, box), tip);
    root.replaceChildren(page);
    showHistory(Boolean(host.xsHistory));
    placeSheet(mover, box);
    const again = focusName && root.querySelector(`[data-focus="${CSS.escape(focusName)}"]:enabled`);
    (again || view).focus({ preventScroll: true });
  };

  // --- opening and closing --------------------------------------------------------------------------
  const open = () => {
    host.xsOpen = true;
    root.classList.add("open");
    coverPage(dialog, root);
    draw();
  };
  function close() {
    host.xsOpen = false;
    host.xsPlace = null;
    root.classList.remove("open");
    uncoverPage(dialog, root);
    root.replaceChildren(); // nothing of it stays in the page
  }
  const openWhenAsked = () => {
    const asked = root.isConnected && takeTraceAsked(task.code);
    if (!asked) return;
    host.xsHistory = asked.isHistory;
    open();
  };
  dialog.setAttribute("aria-label", "Trace Logic");
  dialog.onclose = () => { if (host.xsOpen && !dialog.open) close(); }; // Esc, which the browser handles
  listenOnce(host, "xsOnTrace", TRACE_EVENT, openWhenAsked);
  listenOnce(host, "xsOnEscape", "keydown", onEscape);
  // another page asked for this task (app/page/state.py: open_in_trace_logic): the request served is kept on the
  // document, so that a later drawing of the same task does not open it again
  const { dataset } = document.documentElement;
  if (payload.request && dataset.traceServed !== payload.request) {
    dataset.traceServed = payload.request;
    host.xsOpen = true;
  }
  if (host.xsOpen) open(); else openWhenAsked();
  return () => {
    window.removeEventListener(TRACE_EVENT, openWhenAsked);
    window.removeEventListener("keydown", onEscape);
  };
}
