// WBS Gantt, a Streamlit component (app/ui.py: GANTT) drawn from the data of viz/gantt.py:
// gantt_data. Schedule text (activity and WBS names) comes from the XER file: it is only ever
// written with textContent or as a DOM property, never parsed as HTML.
export default function (component) {
  "use strict";
  const payload = component.data;
  const { setTriggerValue } = component;
  const palette = payload.palette;
  const DAY_MS = 864e5;
  const root = component.parentElement.querySelector("#gantt");
  root.replaceChildren(); // drawn again from scratch when the data change
  root.style.height = payload.height + "px";
  // page colours come from the theme in gantt.css; the bars' from the data
  const colourOf = (category) => `light-dark(${palette[category]}, ${payload.darkPalette[category]})`;
  root.style.setProperty("--Normal", colourOf("Normal"));
  root.style.setProperty("--deleted", payload.linkColours.deleted);
  root.style.setProperty("--path", colourOf("Critical"));
  root.style.setProperty("--row", payload.rowPx + "px"); // the row height gantt.css reads
  // the grid's columns after the name (viz/gantt.py: GRID_COLUMNS), each COLUMN_PX wide
  const columns = payload.columns;
  const COLUMN_PX = { number: 88, date: 108 };
  const columnsPx = columns.reduce((total, column) => total + COLUMN_PX[column.kind], 0);
  root.style.setProperty("--cols", ["1fr", ...columns.map((column) => COLUMN_PX[column.kind] + "px")].join(" "));
  // without the timeline the grid takes the whole width (the Tasks page, P6's Activities view)
  if (!payload.timeline) root.classList.add("grid-only");

  // --- helpers -------------------------------------------------------------------------
  const element = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const timestampMs = (iso) => {
    if (!iso) return null;
    const [datePart, timePart] = iso.split("T");
    const [year, month, dayOfMonth] = datePart.split("-").map(Number);
    const [hour, minute] = (timePart || "00:00").split(":").map(Number);
    return Date.UTC(year, month - 1, dayOfMonth, hour, minute);
  };
  const dayText = (iso) => (iso ? iso.slice(0, 10) : "–");
  const signedText = (value, unit) => {
    if (value === null || value === undefined) return null;
    const sign = value > 0 ? "+" : "";
    return sign + value + " " + unit;
  };

  // --- tree ----------------------------------------------------------------------------
  const rows = payload.rows;
  const byId = new Map(rows.map((row) => [row.id, row]));
  const children = new Map();
  for (const row of rows) {
    if (!row.parent) continue;
    if (!children.has(row.parent)) children.set(row.parent, []);
    children.get(row.parent).push(row.id);
  }
  // the branches opened by the viewer stay open across reruns (a pick, a toggle on the page): the
  // page sends the branches it needs open (the chosen node's, every one under a filter), the host
  // element keeps the viewer's, and the two are merged; the page's epoch changes when it recomputed
  // the open branches (a filter flips, the Ask text changes) and what the browser kept is dropped
  const host = component.parentElement;
  if (host.xsEpoch !== payload.openEpoch) host.xsOpen = null;
  host.xsEpoch = payload.openEpoch;
  const open = new Set([...(host.xsOpen || []), ...payload.open]);
  host.xsOpen = open;
  const maxDepth = Math.max(0, ...rows.filter((row) => row.kind === "wbs").map((row) => row.depth));

  // --- relationships --------------------------------------------------------------------
  // the links of the page (viz/gantt_logic.py), and how many changed ones each row has under it
  const links = payload.links.map(readLink);
  const changedLinks = links.filter((link) => link.change);
  const ancestorsOf = (id) => {
    const ids = [];
    for (let row = byId.get(id); row; row = byId.get(row.parent)) ids.push(row.id);
    return ids;
  };
  const changeCounts = new Map();
  for (const link of changedLinks) {
    for (const id of new Set([...ancestorsOf(link.from), ...ancestorsOf(link.to)])) {
      changeCounts.set(id, (changeCounts.get(id) || 0) + 1);
    }
  }
  const cellText = (row, column) => {
    const value = row[column.key];
    if (value === null || value === undefined) return "";
    return column.kind === "date" ? dayText(value) : value;
  };
  // a cell of the grid: % complete with its meter, a float of 0 or less on the critical colour
  const cell = (row, column) => {
    const text = cellText(row, column);
    const isShown = text !== "";
    const node = element("div", "num");
    if (column.key === "pct" && isShown) {
      const meter = element("span", "meter");
      const level = element("i");
      level.style.width = text + "%";
      meter.append(level);
      node.append(meter);
    }
    const isOut = column.key === "float_d" && isShown && text <= 0;
    node.append(element("span", isOut ? "float none" : null, text));
    return node;
  };

  // what changed on the row since the update compared with, after its name
  const rowMarks = (row) => {
    const marks = [];
    if (row.path_change === "entered") marks.push(["on-path", "entered LP", "Entered the longest path since the update compared with"]);
    if (row.path_change === "left") marks.push(["off-path", "left LP", "Left the longest path since the update compared with"]);
    const count = changeCounts.get(row.id);
    if (count) marks.push(["changed", "Δ" + count, count + " relationship(s) added, deleted or changed"]);
    return marks.map(([kind, label, help]) => {
      const mark = element("span", "mark " + kind, label);
      mark.title = help;
      return mark;
    });
  };

  const selectedTask = byId.has(payload.selected) && byId.get(payload.selected).kind === "task" ? payload.selected : null;

  // --- view state ------------------------------------------------------------------------
  // Everything the viewer can change about the view is here, before anything reads it, and
  // applyView (called by render) is the one place that puts it on the page: the window and
  // scale the time axis reads, the "whole" class, the "Whole project" button, the grid width.
  //   the window and scale: the page's, or the project's on the month scale under "Whole project"
  //   host.xsWhole:      set under "Whole project" (the branches and width to give back); kept on
  //                      the host across reruns, as the open branches
  //   host.xsGridPx:     the width the viewer chose by dragging the separator, "Fit names" or
  //                      "Whole project"; kept across reruns
  //   host.xsMode:       the rows shown: "wbs" (the tree), "path" (longest path and changes) or
  //                      "driving" (the driving path of the activity picked)
  //   host.xsHidden:     the link families switched off in the legend
  //   host.xsPanel:      whether the list of changed relationships is open
  //   host.xsPlaying:    whether the updates are played one after the other
  // the driving links are on from the start, except on a large schedule where they would cover the bars
  const DRIVING_MAX = 1500;
  if (!host.xsHidden) host.xsHidden = new Set(links.length > DRIVING_MAX ? ["driving", "other"] : ["other"]);
  const mode = () => {
    if (!payload.hasLogic || (host.xsMode === "driving" && !selectedTask)) return "wbs";
    return host.xsMode || "wbs";
  };
  let windowStartMs = timestampMs(payload.window[0]);
  let windowEndMs = timestampMs(payload.window[1]);
  let timescale = payload.timescale;
  const isWhole = () => Boolean(host.xsWhole);
  let wholeButton = null; // set with the toolbar; none on the grid alone

  // The grid width, in order: the viewer's (a drag, "Fit names", or "Whole project"), else the
  // grid fitted to its longest WBS label (indent, toggle, code and name, in bold) and the columns
  // shown, so a WBS name is read whole; at least 320 px, at most 60 % of the page so the timeline
  // keeps its share. An activity's name is still cut, its full text in its tooltip.
  // The labels are measured on a hidden row with the page's own styles, once at the start and again
  // once the fonts are loaded (not at every render: a large schedule has many rows).
  const MIN_GRID_PX = 240; // the name and its number columns
  const MIN_NAMES_PX = 120; // the name alone: under "Whole project" and on a narrow page
  const MIN_TIMELINE_PX = 160;
  const WHOLE_GRID_SHARE = 0.4;
  const labelsWidthPx = (kinds) => {
    const probe = element("div", "row");
    probe.style.cssText = "position: absolute; visibility: hidden; display: block; width: max-content;";
    const name = element("div", "name");
    probe.append(name);
    root.append(probe);
    let widest = 0;
    for (const row of rows) {
      if (!kinds.includes(row.kind)) continue;
      probe.className = "row " + row.kind; // a WBS label is bold
      name.style.paddingLeft = 8 + row.depth * 16 + "px";
      name.replaceChildren(element("span", "toggle", "▸"), element("span", "code", row.code), element("span", "text", row.name), ...rowMarks(row));
      widest = Math.max(widest, probe.getBoundingClientRect().width);
    }
    probe.remove();
    // + 4 px: widths are fractional, and a label 1 px short of its width is cut with an ellipsis
    return Math.ceil(widest) + 4;
  };
  // The number columns are hidden under "Whole project" and, by gantt.css, on a narrow page: what
  // the stylesheet does is read from the header, so the breakpoint is written in one place only.
  const areColumnsShown = () => {
    if (isWhole() || !columns.length) return false;
    return getComputedStyle(gridHeader.children[1]).display !== "none";
  };
  const shownColumnsPx = () => (areColumnsShown() ? columnsPx : 0);
  const minGridPx = () => (areColumnsShown() ? MIN_GRID_PX : MIN_NAMES_PX);
  const maxGridPx = () => Math.max(minGridPx(), root.clientWidth - MIN_TIMELINE_PX);
  const clampGridPx = (px) => Math.round(Math.min(maxGridPx(), Math.max(minGridPx(), px)));
  // the width that shows every name (WBS and activity) of the view as it is now
  const namesFitPx = () => labelsWidthPx(["wbs", "task"]) + shownColumnsPx();
  let wbsLabelsPx = 0;
  const measureWbsLabels = () => { wbsLabelsPx = labelsWidthPx(["wbs"]); };
  // the viewer's width, narrowed when the page is: the timeline keeps MIN_TIMELINE_PX
  const gridWidthCss = () => {
    if (host.xsGridPx) return Math.min(host.xsGridPx, maxGridPx()) + "px";
    return "min(" + Math.max(320, wbsLabelsPx + shownColumnsPx()) + "px, 60vw, " + maxGridPx() + "px)";
  };
  const showWholeProjectButton = () => {
    wholeButton.replaceChildren(element("span", null, isWhole() ? "Back to my view" : "Whole project"));
    wholeButton.setAttribute("aria-pressed", String(isWhole()));
  };
  const applyWindow = () => {
    const shownWindow = isWhole() ? payload.projectWindow : payload.window;
    windowStartMs = timestampMs(shownWindow[0]);
    windowEndMs = timestampMs(shownWindow[1]);
    timescale = isWhole() ? "month" : payload.timescale;
  };
  const applyGridWidth = () => {
    root.classList.toggle("whole", isWhole());
    root.style.setProperty("--grid-w", gridWidthCss());
  };
  const applyView = () => {
    if (!payload.timeline) return; // the grid alone has no window, timescale or separator
    applyWindow();
    applyGridWidth();
    showWholeProjectButton();
  };

  const openEverything = () => { for (const id of children.keys()) open.add(id); };
  const setGridPx = (px) => {
    host.xsGridPx = clampGridPx(px);
    render();
  };
  const fitNames = () => setGridPx(namesFitPx());
  // "Whole project": every branch open, the grid down to the names (no number column), the
  // timeline over the project's span; a second click brings back the branches and width the
  // viewer had (the window and timescale follow from isWhole in applyView).
  const startWholeProject = () => {
    host.xsWhole = { open: [...open], gridPx: host.xsGridPx };
    openEverything();
    host.xsGridPx = clampGridPx(Math.min(namesFitPx(), root.clientWidth * WHOLE_GRID_SHARE));
  };
  const stopWholeProject = () => {
    open.clear();
    for (const id of host.xsWhole.open) open.add(id);
    host.xsGridPx = host.xsWhole.gridPx;
    host.xsWhole = null;
  };
  const toggleWholeProject = () => {
    if (isWhole()) stopWholeProject(); else startWholeProject();
    render();
  };
  if (payload.timeline) {
    measureWbsLabels();
    if (isWhole()) openEverything(); // a rerun brings the page's branches back: the view stays whole
    if (document.fonts) document.fonts.ready.then(() => { measureWbsLabels(); render(); });
  }

  // the activities a mode keeps, with the WBS rows above them; null: every row of the tree
  const keptIds = () => {
    if (mode() === "wbs") return null;
    let taskIds;
    if (mode() === "driving") {
      taskIds = drivingPathOf(selectedTask, links);
    } else {
      taskIds = new Set(rows.filter((row) => row.path || row.path_change).map((row) => row.id));
      for (const link of changedLinks) taskIds.add(link.from).add(link.to);
    }
    return new Set([...taskIds].flatMap(ancestorsOf));
  };
  const visibleRows = () => {
    const kept = keptIds();
    if (kept) return rows.filter((row) => kept.has(row.id));
    const shownIds = new Set();
    const visible = [];
    for (const row of rows) {
      if (!row.parent || (shownIds.has(row.parent) && open.has(row.parent))) {
        shownIds.add(row.id);
        visible.push(row);
      }
    }
    return visible;
  };

  // --- skeleton ------------------------------------------------------------------------
  const viewBar = element("div", "toolbar views");
  const toolbar = element("div", "toolbar tree"); // the tree's own tools, in the corner of the header
  const button = (label, onClick, bar = toolbar) => {
    const buttonElement = element("button", null, label);
    buttonElement.type = "button";
    buttonElement.addEventListener("click", onClick);
    bar.append(buttonElement);
    return buttonElement;
  };
  const treeButtons = [];
  const treeButton = (label, onClick, name) => { treeButtons.push(named(button(label, onClick), name)); };
  const named = (tool, name) => {
    tool.title = name;
    tool.setAttribute("aria-label", name);
    return tool;
  };
  treeButton("−", () => { open.clear(); render(); }, "Collapse all");
  treeButton("+", () => { openEverything(); render(); }, "Expand all");
  if (payload.timeline) {
    wholeButton = button("Whole project", toggleWholeProject, viewBar);
    wholeButton.title = "Every branch open, the names only, the timeline over the whole project.";
    named(button("↔", fitNames), "Fit names").title = "Fit names: widen the activity columns to the longest name. Drag the separator to set any width.";
  }
  toolbar.append(element("span", "sep"));
  for (let level = 1; level <= Math.min(maxDepth + 1, 6); level++) {
    treeButton(String(level), () => {
      open.clear();
      for (const row of rows) if (row.kind === "wbs" && row.depth < level) open.add(row.id);
      render();
    }, "Open the WBS to level " + level);
  }
  const legend = element("div", "legend");
  const legendItem = (swatchClass, text) => {
    const item = element("span");
    const swatch = element("i", swatchClass);
    item.append(swatch, element("span", null, text));
    legend.append(item);
    return swatch;
  };
  for (const category of payload.categories) {
    legendItem("swatch", category).style.setProperty("--colour", colourOf(category));
  }
  if (payload.compareLabel) legendItem("ring", payload.compareLabel);

  // the command bar: what is shown, a search, the list of changes, the full screen
  const showModes = () => {
    modes.replaceChildren();
    for (const tool of treeButtons) tool.disabled = mode() !== "wbs";
    const offered = [["wbs", "WBS"], ["path", "Longest path + changes"]];
    if (selectedTask) offered.push(["driving", "Driving path of " + byId.get(selectedTask).code]);
    for (const [name, label] of offered) {
      const choice = button(label, () => { host.xsMode = name; showModes(); render(); scroll.scrollTop = 0; }, modes);
      choice.setAttribute("aria-pressed", String(mode() === name));
    }
  };
  const modes = element("div", "segments");
  modes.setAttribute("role", "group");
  modes.setAttribute("aria-label", "Rows shown");
  const find = element("input", "find");
  find.type = "search";
  find.placeholder = "Find an Activity ID, name or WBS";
  find.setAttribute("aria-label", "Find an Activity ID, a name or a WBS node; Enter goes to the next one");
  const found = element("span", "label");
  found.setAttribute("role", "status");
  viewBar.prepend(modes, find, found, element("span", "gap"));
  let panelButton = null;
  if (payload.timeline) {
    if (payload.hasLogic) {
      panelButton = button("Changes (" + changedLinks.length + ")", () => {
        host.xsPanel = !host.xsPanel;
        showPanel();
        render();
      }, viewBar);
      panelButton.title = "The relationships added, deleted or changed since the update compared with.";
    }
    if (document.fullscreenEnabled) {
      const fullButton = button("Full screen", () => {
        if (isFull()) document.exitFullscreen(); else root.requestFullscreen();
      }, viewBar);
      fullButton.className = "full-button";
    }
  }
  // the component is in a shadow tree: the document names its host, the tree itself the element
  const isFull = () => root.getRootNode().fullscreenElement === root;

  // the legend of the links: each button shows or hides a family
  const linkBar = element("div", "toolbar relations");
  const FAMILIES = [
    ["added", "added", "Added since the update compared with"],
    ["deleted", "deleted", "Deleted since the update compared with"],
    ["changed", "type or lag changed", "Relationship type or lag changed since the update compared with"],
    ["path", "longest path", "Driving relationships between two activities of the longest path"],
    ["driving", "driving", "Solid line: the relationship sets its successor's early dates"],
    ["other", payload.isDrivingKnown ? "non-driving" : "other (driving not known)", "Dashed line: the relationship has slack"],
  ];
  const showLinkBar = () => {
    linkBar.replaceChildren();
    for (const [family, label, help] of FAMILIES) {
      if (family === "driving" && !payload.isDrivingKnown) continue;
      const choice = button(null, () => {
        if (host.xsHidden.has(family)) host.xsHidden.delete(family); else host.xsHidden.add(family);
        showLinkBar();
        render();
      }, linkBar);
      choice.append(element("i", "line " + family), element("span", null, label));
      choice.title = help;
      choice.setAttribute("aria-pressed", String(!host.xsHidden.has(family)));
    }
  };

  // --- update strip ---------------------------------------------------------------------
  // one button per weekly update; Play opens them one after the other, the bars moving in between.
  // The page draws the update: the browser sends its index only.
  const PLAY_MS = 1600;
  const strip = element("div", "strip");
  const shownUpdate = payload.updates.findIndex((update) => update.shown);
  let playTimer = 0;
  const openUpdate = (index) => setTriggerValue("update", index);
  const stopPlaying = () => { host.xsPlaying = false; clearTimeout(playTimer); showPlay(); };
  const playNext = () => {
    if (shownUpdate >= payload.updates.length - 1) stopPlaying();
    else playTimer = setTimeout(() => openUpdate(shownUpdate + 1), PLAY_MS);
  };
  let playButton = null;
  const showPlay = () => {
    playButton.setAttribute("aria-label", host.xsPlaying ? "Pause" : "Play the updates one after the other");
    playButton.title = playButton.getAttribute("aria-label");
    playButton.replaceChildren(element("i", host.xsPlaying ? "pause" : "play"));
  };
  const isLost = (update) => Boolean(update.shift) && update.shift < 0;
  const updateButton = (update, index) => {
    const choice = button(null, () => { stopPlaying(); openUpdate(index); }, stops);
    choice.className = "update" + (isLost(update) ? " lost" : "");
    if (update.shown) choice.setAttribute("aria-current", "true");
    const head = element("span", "date", update.date);
    const shift = signedText(update.shift, "wd");
    const tally = element("span", "tally");
    const move = element("span", "move" + (update.shift ? (isLost(update) ? " loss" : " gain") : ""), index ? shift || "–" : "first");
    for (const [kind, mark] of [["added", "+"], ["deleted", "✕"], ["changed", "Δ"]]) {
      if (update[kind]) tally.append(element("span", kind, mark + update[kind]));
    }
    choice.title = [
      update.date, "Forecast finish: " + (shift || "–") + " since the update before",
      "Relationships: " + update.added + " added, " + update.deleted + " deleted, " + update.changed + " changed",
    ].join("\n");
    move.append(tally);
    choice.append(head, move);
  };
  const stops = element("div", "stops");
  const svgNode = (tag, className, attributes) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    node.setAttribute("class", className);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    return node;
  };
  if (payload.updates.length > 1) {
    playButton = button(null, () => {
      if (host.xsPlaying) { stopPlaying(); return; }
      host.xsPlaying = true;
      showPlay();
      if (shownUpdate >= payload.updates.length - 1) openUpdate(0); else openUpdate(shownUpdate + 1);
    }, strip);
    playButton.className = "play-button";
    showPlay();
    strip.append(stops);
    payload.updates.forEach(updateButton);
    if (host.xsPlaying) playNext();
  }

  const scroll = element("div", "scroll");
  scroll.tabIndex = 0; // the rows scroll from the keyboard (arrow and page keys)
  const header = element("div", "head");
  const gridHeader = element("div", "ghead cols");
  gridHeader.append(element("div", null, "Activity / WBS"), ...columns.map((column) => element("div", null, column.label)));
  const scale = element("div", "scale");
  header.append(gridHeader, scale);
  const body = element("div", "body");
  const gridColumn = element("div", "gcol");
  const timelineColumn = element("div", "tcol");
  body.append(gridColumn, timelineColumn);
  scroll.append(header, body);
  const tip = element("div", "tip");
  const panel = element("aside", "panel");
  panel.setAttribute("aria-label", "Changed relationships");
  const main = element("div", "main");
  main.append(scroll, panel);
  gridHeader.firstChild.append(toolbar);
  const footer = element("div", "footer");
  if (payload.hasLogic) { showLinkBar(); footer.append(linkBar); }
  footer.append(legend);
  root.append(viewBar, main, footer);
  if (payload.updates.length > 1) root.append(strip);
  root.append(tip);
  showModes();
  if (!payload.hasLogic) modes.style.display = "none";

  // --- separator between the grid and the timeline ---------------------------------------
  // dragged with a mouse, a pen or a finger; from the keyboard: arrows move it, Home narrows the
  // grid to its least, End fits the names; a double click fits the names
  const KEY_STEP_PX = 24;
  const splitter = element("div", "splitter");
  splitter.tabIndex = 0;
  splitter.setAttribute("role", "separator");
  splitter.setAttribute("aria-orientation", "vertical");
  splitter.setAttribute("aria-label", "Width of the activity columns");
  splitter.title = "Drag to resize, double-click to fit the names";
  if (payload.timeline) root.append(splitter);
  const placeSplitter = () => {
    const gridPx = gridColumn.offsetWidth;
    splitter.style.left = scroll.offsetLeft + gridPx + "px";
    splitter.style.top = scroll.offsetTop + "px";
    splitter.style.height = scroll.offsetHeight + "px";
    splitter.setAttribute("aria-valuemin", String(minGridPx()));
    splitter.setAttribute("aria-valuemax", String(maxGridPx()));
    splitter.setAttribute("aria-valuenow", String(gridPx));
  };
  splitter.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    splitter.setPointerCapture(event.pointerId);
    splitter.classList.add("drag");
    const startX = event.clientX;
    const startPx = gridColumn.offsetWidth;
    let frame = 0;
    const onMove = (moveEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => setGridPx(startPx + moveEvent.clientX - startX));
    };
    const onUp = () => {
      splitter.classList.remove("drag");
      splitter.removeEventListener("pointermove", onMove);
    };
    splitter.addEventListener("pointermove", onMove);
    splitter.addEventListener("pointerup", onUp, { once: true });
    splitter.addEventListener("pointercancel", onUp, { once: true });
  });
  splitter.addEventListener("dblclick", fitNames);
  splitter.addEventListener("keydown", (event) => {
    const steps = { ArrowLeft: -KEY_STEP_PX, ArrowRight: KEY_STEP_PX };
    if (event.key in steps) setGridPx(gridColumn.offsetWidth + steps[event.key]);
    else if (event.key === "Home") setGridPx(minGridPx());
    else if (event.key === "End") fitNames();
    else return;
    event.preventDefault();
  });

  // --- time axis -----------------------------------------------------------------------
  let width = 1;
  const pixelX = (timeMs) => ((timeMs - windowStartMs) / (windowEndMs - windowStartMs)) * width;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  const monthStarts = () => {
    const starts = [];
    const start = new Date(windowStartMs);
    let year = start.getUTCFullYear();
    let month = start.getUTCMonth() + 1; // the first month boundary inside the window
    for (;;) {
      if (month === 12) { month = 0; year++; }
      const timeMs = Date.UTC(year, month, 1);
      if (timeMs > windowEndMs) return starts;
      starts.push({ timeMs, year, month });
      month++;
    }
  };
  const mondays = () => {
    const weekTicks = [];
    const first = new Date(windowStartMs);
    const daysToMonday = (8 - first.getUTCDay()) % 7 || 7;
    const firstMondayMs = Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), first.getUTCDate() + daysToMonday);
    for (let timeMs = firstMondayMs; timeMs <= windowEndMs; timeMs += 7 * DAY_MS) {
      weekTicks.push({ timeMs, label: String(new Date(timeMs).getUTCDate()).padStart(2, "0") });
    }
    return weekTicks;
  };
  // Two tiers, as in P6: month timescale = years over months, week timescale = months over weeks.
  const ticks = () => {
    const months = monthStarts();
    const startDate = new Date(windowStartMs);
    if (timescale === "week") {
      const top = [{ timeMs: windowStartMs, label: MONTHS[startDate.getUTCMonth()] + " " + startDate.getUTCFullYear() }];
      for (const start of months) top.push({ timeMs: start.timeMs, label: MONTHS[start.month] + " " + start.year });
      return { top, bottom: mondays() };
    }
    const top = [{ timeMs: windowStartMs, label: String(startDate.getUTCFullYear()) }];
    for (const start of months) if (start.month === 0) top.push({ timeMs: start.timeMs, label: String(start.year) });
    return { top, bottom: months.map((start) => ({ timeMs: start.timeMs, label: MONTHS[start.month] })) };
  };

  const drawScale = ({ top, bottom }) => {
    scale.replaceChildren();
    const place = (tickList, className, minGapPx) => {
      let lastLeft = -Infinity;
      for (const tick of tickList) {
        const left = pixelX(tick.timeMs);
        if (left - lastLeft < minGapPx) continue; // too close to the previous label
        const node = element("div", className, tick.label);
        node.style.left = left + "px";
        scale.append(node);
        lastLeft = left;
      }
    };
    place(top, "tick", 70);
    place(bottom, "tick tier2", 26);
  };

  // --- tooltip -------------------------------------------------------------------------
  const tooltipLines = (row) => {
    const lines = [["Start", dayText(row.start)], ["Finish", dayText(row.finish)]];
    if (row.kind === "task") {
      lines.push(["Status", row.status], ["% complete", row.pct === null ? "–" : row.pct + " %"]);
      lines.push(["Total float", row.float_d === null ? "–" : row.float_d + " d"]);
      if (payload.compareLabel) {
        const shift = signedText(row.shift_wd, "wd");
        lines.push(["Finish vs " + payload.compareLabel, row.cmp_finish ? shift || "–" : "not in " + payload.compareLabel]);
      }
    } else {
      lines.push(["% complete", row.pct === null ? "–" : row.pct + " %"], ["Activities", row.activities]);
      const shift = signedText(row.shift_wd, "wd");
      if (shift) lines.push(["Finish vs BL (baselined tasks)", shift]);
    }
    return lines;
  };
  const showTip = (row, event) => {
    tip.replaceChildren(element("div", "title", (row.code ? row.code + "  " : "") + row.name));
    for (const [label, value] of tooltipLines(row)) tip.append(element("div", "line", label + ": " + value));
    tip.style.display = "block";
    const tipRect = tip.getBoundingClientRect();
    const left = Math.min(event.clientX + 14, window.innerWidth - tipRect.width - 8);
    const top = event.clientY + 14 + tipRect.height > window.innerHeight ? event.clientY - tipRect.height - 10 : event.clientY + 14;
    tip.style.left = Math.max(4, left) + "px";
    tip.style.top = Math.max(4, top) + "px";
  };
  const hideTip = () => { tip.style.display = "none"; };

  // --- rows ----------------------------------------------------------------------------
  // Only the rows in view (plus a margin) exist in the DOM: a 15,000-activity schedule
  // draws as fast as a small one. Events are handled once per column, not per row.
  const BUFFER = 30; // rows drawn above and below the visible ones
  const SVG_NAMESPACE = "http://www.w3.org/2000/svg";
  for (const row of rows) {
    row.startMs = timestampMs(row.start);
    row.finishMs = timestampMs(row.finish);
    row.compareStartMs = timestampMs(row.cmp_start);
    row.compareFinishMs = timestampMs(row.cmp_finish);
  }
  let shown = [];
  let indexById = new Map();
  let drawn = [-1, -1];

  const gridLayer = element("div", "layer");
  const timeLayer = element("div", "layer");
  const gridLines = element("div", "layer");
  const linkSvg = document.createElementNS(SVG_NAMESPACE, "svg");
  linkSvg.setAttribute("class", "links");
  gridColumn.append(gridLayer);
  const labelLayer = element("div", "layer labels");
  timelineColumn.append(gridLines, timeLayer, linkSvg, labelLayer);

  const toggle = (row) => {
    if (!children.has(row.id) || mode() !== "wbs") return; // the other modes draw their rows open
    if (open.has(row.id)) open.delete(row.id); else open.add(row.id);
    render();
  };

  // the opening both columns share: its class (the row's kind, "sel" when picked), place and data-i
  // a WBS row is shaded by its level when the page asks for P6's bands (gantt.css .band0 to .band4)
  const rowShell = (className, row, index) => {
    let classes = className + " " + row.kind;
    if (row.id === payload.selected) classes += " sel";
    if (row.id === host.xsFound) classes += " found";
    if (payload.levelBands && row.kind === "wbs") classes += " band" + Math.min(row.depth, 4);
    const shell = element("div", classes);
    shell.style.top = index * payload.rowPx + "px";
    shell.dataset.i = String(index);
    return shell;
  };

  const gridRow = (row, index) => {
    const shell = rowShell("row cols", row, index);
    const name = element("div", "name");
    name.style.paddingLeft = 8 + row.depth * 16 + "px";
    let arrow = "";
    if (children.has(row.id)) arrow = mode() !== "wbs" || open.has(row.id) ? "▾" : "▸";
    name.append(element("span", "toggle", arrow));
    if (row.code) name.append(element("span", "code", row.code));
    const text = element("span", "text", row.name);
    text.title = row.name;
    name.append(text, ...rowMarks(row));
    shell.append(name, ...columns.map((column) => cell(row, column)));
    return shell;
  };

  const finishMs = rows.reduce((latest, row) => (row.finishMs === null ? latest : Math.max(latest || 0, row.finishMs)), null);
  const box = (className, startMs, endMs) => {
    const node = element("div", className);
    const left = pixelX(startMs);
    node.style.left = left + "px";
    node.style.width = Math.max(2, pixelX(endMs) - left) + "px";
    return node;
  };

  // where the longest path runs under each WBS row: the spans of the activities below it, joined
  const PATH_GAP_MS = 4 * DAY_MS; // a weekend between two activities does not cut the line
  const pathSpans = new Map();
  for (const row of rows) {
    if (!row.path || row.startMs === null || row.finishMs === null) continue;
    for (const id of ancestorsOf(row.id).slice(1)) {
      if (!pathSpans.has(id)) pathSpans.set(id, []);
      pathSpans.get(id).push([row.startMs, row.finishMs]);
    }
  }
  for (const [id, spans] of pathSpans) pathSpans.set(id, mergedSpans(spans, PATH_GAP_MS));
  const dataDateMs = payload.dataDate ? timestampMs(payload.dataDate) : -Infinity;

  // --- motion --------------------------------------------------------------------------
  // The browser's own animations, none when the viewer asks for less motion. Bars slide from their
  // dates in the update drawn before (kept on the host); rows slide to their new place when a branch
  // opens or the rows shown change; links are drawn in.
  const isCalm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const animate = (node, frames, duration) => {
    if (!isCalm) node.animate(frames, { duration, easing: "cubic-bezier(.2,.7,.2,1)" });
  };
  const datesBefore = host.xsDates || new Map();
  let isFirstDraw = true;
  const moved = (node, row) => {
    const before = datesBefore.get(row.id);
    if (!isFirstDraw || !before || (before[0] === row.startMs && before[1] === row.finishMs)) return node;
    const from = { left: pixelX(row.milestone === "start" ? before[0] : before[1]) + "px" };
    const to = { left: node.style.left };
    if (!row.milestone) {
      from.left = pixelX(before[0]) + "px";
      from.width = Math.max(2, pixelX(before[1]) - pixelX(before[0])) + "px";
      to.width = node.style.width;
    }
    animate(node, [from, to], 700);
    return node;
  };
  let placeBefore = null; // row id -> its index before the rows shown changed, for one draw
  const slideRow = (node, row, index) => {
    if (!placeBefore) return;
    const before = placeBefore.get(row.id);
    if (before === index) return;
    if (before === undefined) { animate(node, [{ opacity: 0 }, { opacity: 1 }], 220); return; }
    const distance = Math.max(-400, Math.min(400, (before - index) * payload.rowPx));
    animate(node, [{ transform: `translateY(${distance}px)` }, { transform: "none" }], 220);
  };

  const timelineRow = (row, index) => {
    const shell = rowShell("trow", row, index);
    if (row.kind === "wbs") {
      if (row.startMs !== null && row.finishMs !== null) {
        const summary = box("summary", row.startMs, row.finishMs);
        const complete = element("i");
        complete.style.width = (row.pct || 0) + "%";
        summary.append(complete);
        shell.append(moved(summary, row));
      }
      for (const [startMs, finishMs] of pathSpans.get(row.id) || []) shell.append(box("path-span", startMs, finishMs));
      return shell;
    }
    if (row.compareStartMs !== null && row.compareFinishMs !== null && !row.milestone) {
      shell.append(box("outline", row.compareStartMs, row.compareFinishMs));
    }
    const colour = colourOf(row.category in palette ? row.category : "Normal");
    if (row.milestone) {
      const milestoneMs = row.milestone === "start" ? row.startMs : row.finishMs;
      if (milestoneMs !== null) {
        const diamond = element("div", "diamond");
        diamond.style.left = pixelX(milestoneMs) + "px";
        diamond.style.setProperty("--colour", colour);
        shell.append(moved(diamond, row));
      }
    } else if (row.startMs !== null && row.finishMs !== null) {
      const bar = box("bar", row.startMs, row.finishMs);
      bar.style.setProperty("--colour", colour);
      const doneMs = Math.min(dataDateMs, row.finishMs) - row.startMs;
      if (row.status === "In progress" && doneMs > 0 && row.finishMs > row.startMs) {
        const done = element("div", "done"); // the actual work, up to the data date
        done.style.width = (100 * doneMs) / (row.finishMs - row.startMs) + "%";
        done.style.background = colourOf("Complete");
        bar.append(done);
      }
      shell.append(moved(bar, row));
    }
    return shell;
  };

  // --- overview ------------------------------------------------------------------------
  // every row shown, on one narrow column beside the chart: a frame marks the rows on screen, a click
  // or a drag goes there. Drawn on a canvas, so that thousands of rows cost one node.
  const overview = element("div", "overview");
  overview.title = "All the rows: click or drag to go there";
  overview.setAttribute("aria-hidden", "true"); // the rows themselves scroll from the keyboard
  const picture = element("canvas");
  const frame = element("i");
  overview.append(picture, frame);
  if (payload.timeline) main.insertBefore(overview, panel);
  const placeFrame = () => {
    const scale = overview.clientHeight / Math.max(1, scroll.scrollHeight);
    frame.style.top = scroll.scrollTop * scale + "px";
    frame.style.height = scroll.clientHeight * scale + "px";
  };
  const drawOverview = () => {
    const isUseful = scroll.scrollHeight > scroll.clientHeight + payload.rowPx;
    overview.classList.toggle("off", !isUseful);
    if (!isUseful) return;
    const ratio = window.devicePixelRatio || 1;
    picture.width = overview.clientWidth * ratio;
    picture.height = overview.clientHeight * ratio;
    const pen = picture.getContext("2d");
    const inks = { path: getComputedStyle(pathInk).color, rest: getComputedStyle(restInk).color };
    const rowHeight = picture.height / shown.length;
    shown.forEach((row, index) => {
      if (row.kind !== "task" || row.startMs === null || row.finishMs === null) return;
      const left = (pixelX(row.startMs) / width) * picture.width;
      pen.fillStyle = row.path ? inks.path : inks.rest;
      pen.fillRect(left, index * rowHeight, Math.max(2, (pixelX(row.finishMs) / width) * picture.width - left), Math.max(1, Math.min(2 * ratio, rowHeight * 0.6)));
    });
    placeFrame();
  };
  const pathInk = element("b", "path-ink"); // the canvas reads its colours from the page's
  const restInk = element("b", "rest-ink");
  overview.append(pathInk, restInk);
  const goThere = (event) => {
    const share = (event.clientY - overview.getBoundingClientRect().top) / overview.clientHeight;
    scroll.scrollTop = share * scroll.scrollHeight - scroll.clientHeight / 2;
  };
  overview.addEventListener("pointerdown", (event) => { overview.setPointerCapture(event.pointerId); goThere(event); });
  overview.addEventListener("pointermove", (event) => { if (event.buttons) goThere(event); });

  // --- links ---------------------------------------------------------------------------
  const linkKey = (link) => link.from + " " + link.to + " " + link.type;
  const touchesSelected = (link) => selectedTask !== null && (link.from === selectedTask || link.to === selectedTask);
  const isLinkShown = (link) => {
    if (linkKey(link) === host.xsFocus || touchesSelected(link)) return true;
    if (mode() === "driving" && link.isDriving && !link.change) return true;
    return !host.xsHidden.has(linkFamily(link));
  };
  // an activity under a closed branch: its link ends on the nearest WBS row shown, at its own date
  // (the other modes leave activities out on purpose: a link to one of them is not drawn)
  const shownIndex = (id) => {
    if (mode() !== "wbs") return indexById.get(id);
    for (const rowId of ancestorsOf(id)) if (indexById.has(rowId)) return indexById.get(rowId);
    return undefined;
  };
  const endOf = (id, atStart) => {
    const row = byId.get(id);
    let timeMs = atStart ? row.startMs : row.finishMs;
    if (row.milestone) timeMs = row.milestone === "start" ? row.startMs : row.finishMs;
    const index = shownIndex(id);
    if (index === undefined || timeMs === null) return null;
    return { x: pixelX(timeMs), y: (index + 0.5) * payload.rowPx, half: shown[index].kind === "wbs" ? 3 : 5, index };
  };
  // the links to draw with the rows as they are shown, routed once: scrolling only picks among them
  let routedLinks = [];
  const routeLinks = () => {
    const entering = new Map(); // successor -> links already routed into it
    routedLinks = [];
    for (const link of links) {
      if (!isLinkShown(link)) continue;
      const from = endOf(link.from, link.type === "SS" || link.type === "SF");
      const to = endOf(link.to, link.type === "FS" || link.type === "SS");
      if (!from || !to || from.index === to.index) continue;
      const lane = entering.get(link.to) || 0;
      entering.set(link.to, lane + 1);
      const corners = linkCorners(link.type, from, to, Math.min(lane, 6), payload.rowPx);
      const rowsCrossed = [Math.min(from.index, to.index), Math.max(from.index, to.index)];
      routedLinks.push({ link, corners, rowsCrossed, nodes: [] });
    }
    // what changed is drawn last, over the rest
    routedLinks.sort((a, b) => Boolean(a.link.change) - Boolean(b.link.change));
  };
  const MARKS = { added: "+ ", deleted: "✕ ", changed: "Δ " };
  // the label of a link beside its longest vertical run, moved up or down until it covers no other one
  const placeLabel = (link, middle, placed) => {
    const text = (MARKS[link.change] || "") + link.label;
    const labelPx = text.length * 7 + 14;
    const left = middle.x + 6 + labelPx < width ? middle.x + 6 : Math.max(0, middle.x - 6 - labelPx);
    for (const offset of [0, 20, -20, 40, -40, 60, -60]) {
      const top = middle.y - 9 + offset;
      const isTaken = placed.some((other) => Math.abs(other.top - top) < 19 && left < other.left + other.px && other.left < left + labelPx);
      if (isTaken || top < 0) continue;
      placed.push({ left, top, px: labelPx });
      const label = element("div", "link-label " + linkFamily(link), text);
      label.style.left = left + "px";
      label.style.top = top + "px";
      return label;
    }
    return null; // no room: the list of changes has it
  };
  // the longest path flows, while few enough of its links are shown for the browser to redraw them at ease
  const FLOW_MAX = 60;
  // the links of the row under the pointer, the others stepping back
  const lightLinks = (index) => {
    let isAny = false;
    for (const { rowsCrossed, nodes } of routedLinks) {
      const isLit = index >= 0 && rowsCrossed.includes(index);
      isAny = isAny || (isLit && nodes.length > 0);
      for (const node of nodes) node.classList.toggle("lit", isLit);
    }
    linkSvg.classList.toggle("lighting", isAny);
  };
  const drawLinks = (firstIndex, lastIndex) => {
    const lines = [];
    const labels = [];
    const placed = [];
    const isFlowing = routedLinks.filter(({ link }) => linkFamily(link) === "path").length <= FLOW_MAX;
    for (const { link, corners, rowsCrossed, nodes } of routedLinks) {
      nodes.length = 0;
      if (rowsCrossed[1] < firstIndex || rowsCrossed[0] > lastIndex) continue; // crosses no drawn row
      const isFocus = linkKey(link) === host.xsFocus;
      const isDashed = !link.isDriving && link.change !== "deleted" && payload.isDrivingKnown;
      const classes = "link " + linkFamily(link) + (isDashed ? " dashed" : "") + (isFocus ? " focus" : "");
      const line = svgNode("path", classes, { d: roundedPath(corners) });
      const middle = middleOf(corners);
      nodes.push(line, svgNode("path", "head " + linkFamily(link), { d: arrowHead(corners) }));
      if (isFlowing && linkFamily(link) === "path") nodes.push(svgNode("path", "flow", { d: roundedPath(corners) }));
      if (link.change === "deleted") {
        nodes.push(svgNode("path", "link deleted", { d: `M${middle.x - 4},${middle.y - 4} l8,8 m0,-8 l-8,8` }));
      }
      lines.push(...nodes);
      if (link.label && (link.change || isFocus || touchesSelected(link))) labels.push(placeLabel(link, middle, placed));
      if (areLinksNew) drawIn(line, isDashed);
    }
    linkSvg.replaceChildren(...lines);
    labelLayer.replaceChildren(...labels.filter(Boolean));
    if (areLinksNew) animate(labelLayer, [{ opacity: 0 }, { opacity: 1 }], 500);
    areLinksNew = false;
  };
  let areLinksNew = true; // drawn in once, not at each scroll
  const drawIn = (line, isDashed) => {
    if (isDashed) { animate(line, [{ opacity: 0 }, { opacity: 1 }], 500); return; }
    linkSvg.append(line); // measured in the page
    const length = line.getTotalLength();
    animate(line, [{ strokeDasharray: `0 ${length}` }, { strokeDasharray: `${length} 0` }], 600);
  };

  // rows from firstIndex to lastIndex (inclusive) that the scroll position shows, with a margin
  const windowRows = () => {
    const top = scroll.scrollTop - body.offsetTop;
    const firstIndex = Math.max(0, Math.floor(top / payload.rowPx) - BUFFER);
    const lastIndex = Math.min(shown.length - 1, Math.ceil((top + scroll.clientHeight) / payload.rowPx) + BUFFER);
    return [firstIndex, lastIndex];
  };

  const drawWindow = (force) => {
    const [firstIndex, lastIndex] = windowRows();
    if (!force && firstIndex === drawn[0] && lastIndex === drawn[1]) return;
    drawn = [firstIndex, lastIndex];
    const gridRows = [];
    const timelineRows = [];
    for (let index = firstIndex; index <= lastIndex; index++) {
      gridRows.push(gridRow(shown[index], index));
      if (payload.timeline) timelineRows.push(timelineRow(shown[index], index));
      for (const node of [gridRows[gridRows.length - 1], timelineRows[timelineRows.length - 1]]) {
        if (node) slideRow(node, shown[index], index);
      }
    }
    placeBefore = null;
    gridLayer.replaceChildren(...gridRows);
    timeLayer.replaceChildren(...timelineRows);
    drawLinks(firstIndex, lastIndex);
  };

  function render() {
    applyView();
    width = Math.max(1, timelineColumn.clientWidth);
    shown = visibleRows();
    const idsBefore = indexById;
    indexById = new Map(shown.map((row, index) => [row.id, index]));
    const areRowsSame = idsBefore.size === indexById.size && shown.every((row, index) => idsBefore.get(row.id) === index);
    if (!areRowsSame) {
      areLinksNew = true;
      if (idsBefore.size) placeBefore = idsBefore;
    }
    routeLinks();
    const height = shown.length * payload.rowPx;
    root.classList.toggle("full", isFull());
    // with no row the first-paint height stays: it leaves the room the "no activity" notice needs
    // what surrounds the rows: the strip, the bars on one line or more, the header, the legend
    const chromePx = main.offsetTop + header.offsetHeight + 2 + root.clientHeight - main.offsetTop - main.offsetHeight;
    if (shown.length) root.style.height = Math.min(payload.maxHeight, chromePx + Math.max(height, isPanelOpen() ? 260 : 0)) + "px";
    const marks = ticks();
    drawScale(marks);
    gridColumn.style.height = timelineColumn.style.height = height + "px";
    linkSvg.setAttribute("width", String(width));
    linkSvg.setAttribute("height", String(height));
    const lines = marks.bottom.map((tick) => {
      const line = element("div", "vline");
      line.style.left = pixelX(tick.timeMs) + "px";
      line.style.height = height + "px";
      return line;
    });
    if (payload.dataDate) {
      const line = element("div", "vline dd");
      const nowPx = pixelX(timestampMs(payload.dataDate));
      line.style.left = nowPx + "px";
      line.style.height = height + "px";
      const past = element("div", "past");
      past.style.width = Math.max(0, nowPx) + "px";
      past.style.height = height + "px";
      const label = element("div", "now", "Data date");
      label.title = dayText(payload.dataDate);
      label.style.left = Math.max(36, Math.min(width - 36, nowPx)) + "px";
      scale.append(label);
      lines.push(past, line);
    }
    if (finishMs !== null) { // the forecast finish of what is drawn
      const line = element("div", "vline finish");
      line.style.left = pixelX(finishMs) + "px";
      line.style.height = height + "px";
      lines.push(line);
    }
    gridLines.replaceChildren(...lines);
    empty.style.display = shown.length ? "none" : "block";
    drawWindow(true);
    if (payload.timeline) { placeSplitter(); drawOverview(); }
    isFirstDraw = false;
  }

  // --- finding a row, the list of changes -----------------------------------------------
  const revealRow = (id) => {
    if (mode() !== "wbs" && !indexById.has(id)) { host.xsMode = "wbs"; showModes(); }
    for (const ancestor of ancestorsOf(id).slice(1)) open.add(ancestor);
  };
  const goToRow = (id) => {
    const top = Math.max(0, (indexById.get(id) + 1) * payload.rowPx - scroll.clientHeight / 2);
    scroll.scrollTo({ top, behavior: isCalm ? "auto" : "smooth" });
    host.xsFound = id;
    drawWindow(true);
  };
  const plainText = (text) => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  let matchIndex = -1;
  const matchingRows = () => {
    const wanted = plainText(find.value.trim());
    return wanted ? rows.filter((row) => plainText(row.code + " " + row.name).includes(wanted)) : [];
  };
  const showFound = (text) => found.replaceChildren(element("span", null, text));
  find.addEventListener("input", () => {
    matchIndex = -1;
    const count = matchingRows().length;
    showFound(find.value.trim() ? count + " found" + (count ? ", Enter to go" : "") : "");
  });
  find.addEventListener("keydown", (event) => {
    const matches = matchingRows();
    if (event.key !== "Enter" || !matches.length) return;
    matchIndex = (matchIndex + (event.shiftKey ? matches.length - 1 : 1)) % matches.length;
    showFound(matchIndex + 1 + " of " + matches.length);
    revealRow(matches[matchIndex].id);
    render();
    goToRow(matches[matchIndex].id);
  });

  const LIST_MAX = 200; // changes listed: past it the update was rebuilt, the Changelog page has them all
  const isPanelOpen = () => payload.hasLogic && Boolean(host.xsPanel);
  const changeCard = (link) => {
    const successor = byId.get(link.to);
    const card = element("button", "change " + link.change);
    card.type = "button";
    const title = element("span", "ends", byId.get(link.from).code + " → " + successor.code);
    card.append(element("span", "link-label " + link.change, MARKS[link.change] + link.label), title);
    card.append(element("span", "names", byId.get(link.from).name + " → " + successor.name));
    const effects = [...link.notes];
    if (link.isOnPath) effects.unshift("on the longest path");
    if (successor.shift_wd) effects.unshift("successor's finish " + signedText(successor.shift_wd, "wd"));
    if (effects.length) card.append(element("span", "effects", effects.join(" · ")));
    card.addEventListener("click", () => {
      host.xsFocus = linkKey(link);
      revealRow(link.from);
      revealRow(link.to);
      areLinksNew = true;
      render();
      goToRow(link.to);
    });
    return card;
  };
  const showPanel = () => {
    panel.replaceChildren();
    panel.style.display = isPanelOpen() ? "" : "none";
    if (panelButton) panelButton.setAttribute("aria-pressed", String(isPanelOpen()));
    if (!isPanelOpen()) return;
    const ranked = [...changedLinks].sort((a, b) => b.isOnPath - a.isOnPath);
    panel.append(element("div", "panel-title", "Relationships changed since " + (payload.logicSince || "–")));
    panel.append(...ranked.slice(0, LIST_MAX).map(changeCard));
    if (!ranked.length) panel.append(element("div", "empty", "No relationship changed between the activities drawn."));
    if (ranked.length > LIST_MAX) panel.append(element("div", "empty", ranked.length - LIST_MAX + " more on the Changelog page."));
  };

  const empty = element("div", "empty", "No activity matches the filters.");
  scroll.append(empty);

  // one listener per column: hover, tooltip and folding find their row through data-i
  let hovered = -1;
  const setHover = (index) => {
    if (index === hovered) return;
    for (const node of body.querySelectorAll(".hover")) node.classList.remove("hover");
    hovered = index;
    lightLinks(index);
    if (index >= 0) for (const node of body.querySelectorAll(`[data-i="${index}"]`)) node.classList.add("hover");
  };
  const rowIndexAt = (event) => {
    const node = event.target.closest("[data-i]");
    return node ? Number(node.dataset.i) : -1;
  };
  body.addEventListener("mousemove", (event) => {
    const index = rowIndexAt(event);
    setHover(index);
    if (index >= 0) showTip(shown[index], event); else hideTip();
  });
  body.addEventListener("mouseleave", () => { setHover(-1); hideTip(); });
  // the page scrolling under the pointer (wheel outside the chart's own scroll box): the tip would
  // stay where the row was
  window.addEventListener("scroll", hideTip, { passive: true });
  // a WBS row opens or closes; an activity row sends its row id ("a:<Activity ID>") and only
  // that: the page reads every value it shows from the loaded schedule (app/task_panel.py)
  body.addEventListener("click", (event) => {
    const index = rowIndexAt(event);
    if (index < 0) return;
    const row = shown[index];
    host.xsFound = null;
    if (row.kind === "task") setTriggerValue("picked", row.id); else toggle(row);
  });
  // a double click on a WBS row makes it the page's focus ("w:<wbs_id>"); the two single
  // clicks before it toggled the branch twice, so it is left as it was
  body.addEventListener("dblclick", (event) => {
    const index = rowIndexAt(event);
    if (index >= 0 && shown[index].kind === "wbs") setTriggerValue("focus", shown[index].id);
  });

  let pending = false;
  scroll.addEventListener("scroll", () => {
    hideTip();
    host.xsScroll = scroll.scrollTop;
    placeFrame();
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => { pending = false; drawWindow(false); });
  });
  const onResize = () => render();
  window.addEventListener("resize", onResize);
  root.addEventListener("fullscreenchange", onResize);

  const scrollBefore = host.xsScroll || 0;
  showPanel();
  render();
  host.xsDates = new Map(rows.map((row) => [row.id, [row.startMs, row.finishMs]]));
  // the rows stay where the viewer left them; the row picked is brought into view when it is not
  scroll.scrollTop = scrollBefore;
  const selectedIndex = indexById.get(payload.selected);
  const selectedPx = selectedIndex * payload.rowPx;
  const rowsPx = scroll.clientHeight - header.offsetHeight;
  if (selectedIndex > 1 && (selectedPx < scroll.scrollTop || selectedPx + payload.rowPx > scroll.scrollTop + rowsPx)) {
    scroll.scrollTop = (selectedIndex - 1) * payload.rowPx;
  }
  drawWindow(false);
  return () => {
    clearTimeout(playTimer);
    root.removeEventListener("fullscreenchange", onResize);
    window.removeEventListener("resize", onResize);
    window.removeEventListener("scroll", hideTip);
  };
}
