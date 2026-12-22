// WBS Gantt, a Streamlit component (app/ui.py: GANTT) drawn from the data of viz/gantt.py:
// gantt_data. Schedule text (activity and WBS names) comes from the XER file: it is only ever
// written with textContent or as a DOM property, never parsed as HTML.
export default function (component) {
  "use strict";
  const payload = component.data;
  const { setTriggerValue } = component;
  const palette = payload.palette;
  const host = component.parentElement; // kept from one drawing to the next: what the viewer chose stays on it
  const root = host.querySelector("#gantt");
  const dialog = host.querySelector("dialog.cover"); // covers the page with the chart (page_cover.js)
  root.replaceChildren(); // drawn again from scratch when the data change
  root.style.height = payload.height + "px";
  // page colours come from the theme in gantt.css; the bars' from the data
  const colourOf = (category) => `light-dark(${palette[category]}, ${payload.darkPalette[category]})`;
  root.style.setProperty("--Normal", colourOf("Normal"));
  root.style.setProperty("--Complete", colourOf("Complete"));
  root.style.setProperty("--deleted", payload.linkColours.deleted);
  root.style.setProperty("--changed", payload.linkColours.changed);
  root.style.setProperty("--row", payload.rowPx + "px"); // the row height gantt.css reads
  const columns = payload.columns; // the grid's, after the name (viz/gantt.py: GRID_COLUMNS)
  // without the timeline the grid takes the whole width (the Tasks page, P6's Activities view)
  if (!payload.timeline) root.classList.add("grid-only");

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
    return column.kind === "date" ? shortDay(value) : value;
  };
  // a cell of the grid: % complete with its meter, a float under 0 on the late colour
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
    const isOut = column.key === "float_d" && isShown && text < 0;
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

  // the lines of the relationships, as the legend names them
  const LINE_LEGEND = [
    ["added", "added"], ["deleted", "deleted"], ["changed", "type or lag changed"], ["path", "longest path link"],
    ["driving", "driving"], ["other", "not driving"], ["seq", "sequence of the task picked"],
  ];
  const selectedTask = byId.has(payload.selected) && byId.get(payload.selected).kind === "task" ? payload.selected : null;
  // the task picked with what drives it and what it drives: drawn in the accent, nothing else dimmed
  const sequence = selectedTask ? sequenceOf(selectedTask, links) : new Set();
  const isInSequence = (link) => link.isDriving && link.change !== "deleted" && sequence.has(link.from) && sequence.has(link.to);

  // --- view state ------------------------------------------------------------------------
  // Everything the viewer can change about the view is here, before anything reads it, and
  // applyView (called by render) is the one place that puts it on the page: the scale and the
  // timeline's width, the scroll position, the "whole" class, the "Whole project" button, the grid width.
  //   the window:        the project's (viz/gantt.py), whatever the scale: the scales differ by density
  //   the scale:         the page's, or "project" (the timeline fits, no scroll) under "Whole project";
  //                      its density and the timeline's width are worked out by applyScale
  //   host.xsCentreMs:   the date under the middle of the timeline: the scroll position, kept as a date
  //                      on the host across reruns (a scale picked, a task clicked); the data date at
  //                      first and when the update changes (host.xsCentreFor)
  //   host.xsWhole:      set under "Whole project" (the branches and width to give back); kept on
  //                      the host across reruns, as the open branches
  //   host.xsGridPx:     the width the viewer chose by dragging the separator, "Fit names" or
  //                      "Whole project"; kept across reruns
  //   host.xsMode:       the rows shown: "wbs" (the tree), "path" (longest path and changes) or
  //                      "driving" (the driving path of the activity picked)
  //   host.xsLinks:      the relationships the viewer chose: "none", "path", "driving" or "changed"; none chosen,
  //                      the changed ones, or without any change the driving ones (linksShown)
  //   host.xsFull:       whether the chart covers the page (page_cover.js)
  //   host.xsScale:      the scale the viewer picked; none picked, the page's
  //   host.xsFit:        [startMs, finishMs] the timeline frames (the sequence of the task picked), until a scale is picked
  //   host.xsSide:       what stands beside the chart: "task" (the one picked), "changes" or nothing
  //   host.xsColumnPx:   the widths of the columns the viewer set (gantt_columns.js)
  host.xsColumnPx ||= {};
  const columnSet = gridColumns(root, columns, host.xsColumnPx, () => gridHeader.offsetWidth, () => {
    if (payload.timeline) host.xsGridPx ||= gridColumn.offsetWidth; // the grid keeps its width: the name gives way
  });
  const mode = () => {
    if (!payload.hasLogic || (host.xsMode === "driving" && !selectedTask)) return "wbs";
    return host.xsMode || "wbs";
  };
  const windowStartMs = timestampMs(payload.projectWindow[0]);
  const windowEndMs = timestampMs(payload.projectWindow[1]);
  const scalePicked = () => host.xsScale || payload.timescale;
  let timescale = scalePicked();
  let pxPerDay = 1;
  let timelinePx = 1;
  if (host.xsCentreFor !== payload.dataDate) host.xsCentreMs = timestampMs(payload.dataDate);
  host.xsCentreFor = payload.dataDate;
  const isWhole = () => Boolean(host.xsWhole);
  const isFull = () => Boolean(host.xsFull);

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
  const shownColumnsPx = () => (areColumnsShown() ? columnSet.totalPx() : 0);
  const minGridPx = () => (areColumnsShown() ? Math.max(MIN_GRID_PX, columnSet.totalPx() + LEAST_NAME_PX) : MIN_NAMES_PX);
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
  const applyGridWidth = () => {
    root.classList.toggle("whole", isWhole());
    root.style.setProperty("--grid-w", gridWidthCss());
  };
  // the part of the scroller the timeline sees: the grid, fixed at the left, takes the rest
  const timelineViewPx = () => Math.max(1, Math.floor(scroll.clientWidth - gridColumn.getBoundingClientRect().width));
  // The scale's density, and the timeline's width: the scale's px per day, or more when the project
  // would not fill what the grid leaves (the Project scale is that alone: it fits, nothing scrolls).
  // A span framed (host.xsFit) has its own density; the header's units are then those of the nearest scale.
  if (!selectedTask) host.xsFit = null;
  const FIT_MARGIN = 1.25; // the span framed, with air on both sides
  const fittedPxPerDay = () => timelineViewPx() / Math.max(7, ((host.xsFit[1] - host.xsFit[0]) / DAY_MS) * FIT_MARGIN);
  // the header's units: those of the scale, or of the nearest scale when the timeline frames a span
  const headerScale = () => (host.xsFit && !isWhole() ? scaleNear(fittedPxPerDay()) : timescale);
  const applyScale = () => {
    timescale = isWhole() ? "project" : scalePicked();
    const days = Math.max(1, (windowEndMs - windowStartMs) / DAY_MS);
    const density = host.xsFit && !isWhole() ? fittedPxPerDay() : SCALES[timescale].pxPerDay || 0;
    timelinePx = Math.max(timelineViewPx(), Math.round(density * days));
    pxPerDay = timelinePx / days;
    root.style.setProperty("--tl-w", timelinePx + "px");
  };
  // the centre date in the middle of the timeline's visible part; rememberCentre is its reverse, for
  // a scroll by the viewer. A timeline that fits has no place the viewer went to: nothing is kept.
  // Near an end of the project the browser stops short of the centre asked. That place is not one
  // the viewer went to either: kept, it would move the view at each change of scale.
  let placedScrollPx = null;
  const applyScroll = () => {
    if (host.xsCentreMs === null) return;
    scroll.scrollLeft = Math.round(((host.xsCentreMs - windowStartMs) / DAY_MS) * pxPerDay - timelineViewPx() / 2);
    placedScrollPx = scroll.scrollLeft;
  };
  const rememberCentre = () => {
    if (timelinePx <= timelineViewPx()) return;
    if (placedScrollPx === scroll.scrollLeft) return;
    placedScrollPx = null;
    host.xsCentreMs = windowStartMs + ((scroll.scrollLeft + timelineViewPx() / 2) / pxPerDay) * DAY_MS;
  };
  const applyView = () => {
    if (!payload.timeline) return; // the grid alone has no scale, scroll or separator
    applyGridWidth();
    applyScale();
    applyScroll();
  };

  const openEverything = () => { for (const id of children.keys()) open.add(id); };
  const setGridPx = (px) => {
    host.xsGridPx = clampGridPx(px);
    render();
  };
  const fitNames = () => setGridPx(namesFitPx());
  // "Whole project": every branch open, the grid down to the names (no number column), the
  // timeline fitted to the project; another scale brings back the branches and width the
  // viewer had (the scale, and with it the scroll position, follow from isWhole in applyView).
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
  // the choices of the "Scale" list: the scales, then two views of the timeline that are none of them
  const pickScale = (name) => {
    if (isWhole()) stopWholeProject();
    host.xsFit = null;
    if (name === "whole") startWholeProject();
    else if (name === "sequence") frameSequence();
    else host.xsScale = name;
    render();
  };
  // the task picked with what drives it and what it drives, in the middle of the timeline
  const frameSequence = () => {
    const dated = [...sequence].map((id) => byId.get(id)).filter((row) => row && isDated(row));
    if (!dated.length) return;
    host.xsFit = [Math.min(...dated.map((row) => row.startMs)), Math.max(...dated.map((row) => row.finishMs))];
    host.xsCentreMs = (host.xsFit[0] + host.xsFit[1]) / 2;
  };
  const scaleShown = () => (isWhole() ? "whole" : host.xsFit ? "sequence" : timescale);
  if (payload.timeline) {
    measureWbsLabels();
    if (isWhole()) openEverything(); // a rerun brings the page's branches back: the view stays whole
    if (document.fonts) document.fonts.ready.then(() => {
      const measuredPx = wbsLabelsPx;
      measureWbsLabels();
      if (wbsLabelsPx !== measuredPx && scroll.isConnected) render();
    });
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
  legendItem("swatch lp", "on the longest path").title = "Tasks with P6's Longest Path flag: a line under the bar. Not the same as critical, which follows the project's critical path type (total float threshold, or longest path).";
  legendItem("swatch complete", "complete");
  legendItem("swatch neg", "negative float").title = "Total float below 0: the task cannot meet a constraint or the project's finish date as scheduled.";
  if (payload.compareLabel) legendItem("ring", payload.compareLabel).title = "Line under a bar: where the task stood in " + payload.compareLabel + ". The figure after the bar is the finish variance against it, in working days: negative is later, as in P6.";
  // the lines of the relationships drawn, and no other: the legend follows what the chart shows
  const showLineLegend = () => {
    for (const item of [...legend.children]) if (item.querySelector(".line")) item.remove();
    const families = new Set(links.filter(isLinkShown).map((link) => link.change || (isInSequence(link) ? "seq" : linkFamily(link))));
    for (const [family, label] of LINE_LEGEND) if (families.has(family)) legendItem("line " + family, label);
  };

  // --- the command bar -------------------------------------------------------------------
  // a search, three lists that say what is drawn (rows, relationships, scale), the changes, the full screen
  const picker = (label, help, choices, value, onPick) => {
    const field = element("label", "picker");
    field.title = help;
    const list = element("select");
    for (const [name, text] of choices) {
      const option = element("option", null, text);
      option.value = name;
      list.append(option);
    }
    list.value = value;
    list.addEventListener("change", () => onPick(list.value));
    field.append(element("span", null, label), list);
    return field;
  };
  const modes = element("div", "rows-shown");
  const showModes = () => {
    for (const tool of treeButtons) tool.disabled = mode() !== "wbs";
    const offered = [["wbs", "WBS"], ["path", "Longest path + changes"]];
    if (selectedTask) offered.push(["driving", "Driving path of " + byId.get(selectedTask).code]);
    const help = "The rows drawn: the whole tree, the longest path with what changed, or what drives the task picked.";
    modes.replaceChildren(picker("Rows", help, offered, mode(), (name) => {
      host.xsMode = name;
      showModes();
      render();
      scroll.scrollTop = 0;
    }));
  };
  const find = element("input", "find");
  find.type = "search";
  find.placeholder = "Find a task";
  find.setAttribute("aria-label", "Find a Task ID, a name or a WBS node; Enter goes to the next one");
  const found = element("span", "label");
  found.setAttribute("role", "status");
  viewBar.append(find, found, element("span", "gap"), modes);
  const scaleBar = element("div", "scales");
  const showScalePicker = () => {
    const choices = Object.keys(SCALES).map((name) => [name, name[0].toUpperCase() + name.slice(1)]);
    choices.push(["whole", "Whole project, names only"]);
    if (selectedTask) choices.push(["sequence", "Sequence of " + byId.get(selectedTask).code]);
    const help = "Project fits the whole project in the width; Quarter, Month and Week zoom in and scroll sideways. "
      + "Whole project opens every branch and keeps the names alone. Sequence frames the task picked with what drives it and what it drives.";
    scaleBar.replaceChildren(picker("Scale", help, choices, scaleShown(), pickScale));
  };
  let panelButton = null;
  const showFull = () => {
    if (!payload.timeline) return;
    const top = scroll.scrollTop; // a part that moves in the page loses its place
    root.classList.toggle("full", isFull());
    if (isFull()) coverPage(dialog, root); else uncoverPage(dialog, root);
    scroll.scrollTop = top;
    fullButton.replaceChildren(element("span", null, isFull() ? "Exit full screen" : "Full screen"));
    fullButton.setAttribute("aria-pressed", String(isFull()));
  };
  const setFull = (isWanted) => { host.xsFull = isWanted; render(); };
  const fullButton = element("button", null);
  fullButton.type = "button";
  fullButton.title = "The chart over the whole page. Esc, or this button again, brings the page back.";
  fullButton.addEventListener("click", () => setFull(!isFull()));
  dialog.setAttribute("aria-label", "Gantt, full screen");
  dialog.onclose = () => { if (isFull() && !dialog.open) setFull(false); }; // Esc, which the browser handles
  if (payload.timeline) {
    viewBar.append(scaleBar, fullButton);
    if (payload.hasLogic) {
      panelButton = element("button", null, "Changes (" + changedLinks.length + ")");
      panelButton.type = "button";
      panelButton.addEventListener("click", () => setSide(host.xsSide === "changes" ? null : "changes"));
      panelButton.title = "The relationships added, deleted or changed since the update compared with.";
      viewBar.insertBefore(panelButton, fullButton);
    }
  }

  // the relationships drawn: one choice, with the number each one draws
  const linkBar = element("div", "relations");
  const LINK_CHOICES = [
    ["none", "None", () => false, "No relationship drawn, but those of the task picked."],
    ["path", "Longest path", (link) => link.isOnPath && link.change !== "deleted", "Driving relationships between two tasks that carry P6's Longest Path flag: the chain that sets the project finish."],
    ["driving", "Driving", (link) => link.isDriving && link.change !== "deleted", "A relationship drives when it sets its successor's early dates. Recalculated by xerscope's CPM: the XER does not export P6's Driving flag."],
    ["changed", "Changed", (link) => Boolean(link.change), "Relationships added, deleted, or whose type or lag changed since the update compared with."],
  ];
  // Before the viewer chooses: what changed; when nothing did, the driving relationships, so that a chart
  // with its logic on is never bare; on a large schedule they would cover the bars: the longest path then.
  const DRIVING_MAX = 1500;
  const firstChoice = () => {
    if (changedLinks.length) return "changed";
    const driving = links.filter((link) => link.isDriving).length;
    return payload.isDrivingKnown && driving <= DRIVING_MAX ? "driving" : "path";
  };
  const linksFirstShown = firstChoice(); // counted once: linksShown is asked for each link of the schedule
  const linksShown = () => host.xsLinks || linksFirstShown;
  const linkChoice = () => LINK_CHOICES.find(([name]) => name === linksShown()) || LINK_CHOICES[0];
  const showLinkBar = () => {
    const choices = [];
    for (const [name, label, isIn] of LINK_CHOICES) {
      if (name === "driving" && !payload.isDrivingKnown && !payload.isLogicPending) continue;
      const count = name === "none" || payload.isLogicPending ? "" : " · " + links.filter(isIn).length;
      choices.push([name, label + count]);
    }
    const help = LINK_CHOICES.map(([, label, , words]) => label + ": " + words).join("\n");
    linkBar.replaceChildren(picker("Relationships", help, choices, linksShown(), (name) => {
      host.xsLinks = name;
      areLinksNew = true;
      showLinkBar();
      render();
    }));
    if (payload.isLogicPending) {
      const wait = element("span", "pending", "Computing the relationships…");
      wait.setAttribute("role", "status");
      linkBar.append(wait);
    }
  };
  // Drawn without the relationships, so that the page opens at once: the chart asks
  // for them when it is on screen.
  const askLogic = () => {
    // once per request: this script runs again on the same data, and a later drawing without its logic
    // (the run that computed it was stopped, the session dropped the result) carries another number
    if (!payload.isLogicPending || host.xsLogicAsked === payload.logicRequest) return;
    host.xsLogicAsked = payload.logicRequest;
    requestAnimationFrame(() => setTriggerValue("logic", payload.logicRequest));
  };

  const scroll = element("div", "scroll");
  scroll.tabIndex = 0; // the rows scroll from the keyboard (arrow and page keys)
  const header = element("div", "head");
  const gridHeader = element("div", "ghead cols");
  gridHeader.append(element("div", null, "Task / WBS"), ...columnSet.headers());
  const scale = element("div", "scale");
  header.append(gridHeader, scale);
  const body = element("div", "body");
  const gridColumn = element("div", "gcol");
  const timelineColumn = element("div", "tcol");
  body.append(gridColumn, timelineColumn);
  scroll.append(header, body);
  const tip = element("div", "tip");
  const panel = element("aside", "panel");
  const main = element("div", "main");
  main.append(scroll, panel);
  gridHeader.firstChild.append(toolbar);
  const footer = element("div", "footer");
  footer.append(legend);
  if (payload.hasLogic) { showLinkBar(); viewBar.insertBefore(linkBar, payload.timeline ? scaleBar : null); }
  askLogic();
  root.append(viewBar, main, footer);
  root.append(tip);
  showModes();
  if (!payload.hasLogic) modes.style.display = "none";

  const splitter = widthSeparator({
    label: "Width of the activity columns", help: "Drag to resize, double-click to fit the names", turn: 1,
    widthPx: () => gridColumn.offsetWidth, setPx: setGridPx, leastPx: minGridPx, mostPx: maxGridPx, reset: fitNames,
  });
  const placeSplitter = () => {
    splitter.node.style.left = scroll.offsetLeft + gridColumn.offsetWidth + "px";
    splitter.node.style.top = scroll.offsetTop + "px";
    splitter.node.style.height = scroll.clientHeight + scroll.clientTop + "px"; // not over the scrollbar under it
    splitter.announce();
  };
  if (payload.timeline) root.append(splitter.node); // no separator on the grid alone (Tasks)

  // --- time axis -----------------------------------------------------------------------
  const pixelX = (timeMs) => ((timeMs - windowStartMs) / DAY_MS) * pxPerDay;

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
      lines.push(["% complete", row.pct === null ? "–" : row.pct + " %"], ["Tasks", row.activities]);
      const shift = signedText(row.shift_wd, "wd");
      if (shift) lines.push(["Finish vs BL (baselined tasks)", shift]);
    }
    return lines;
  };
  let tipRow = null, tipRect = null; // written and measured once per row: the pointer moves far more often
  const writeTip = (row) => {
    tip.replaceChildren(element("div", "title", (row.code ? row.code + "  " : "") + row.name));
    for (const [label, value] of tooltipLines(row)) tip.append(element("div", "line", label + ": " + value));
    tip.style.display = "block";
    tipRow = row;
    tipRect = tip.getBoundingClientRect();
  };
  const showTip = (row, event) => {
    if (row !== tipRow) writeTip(row);
    const left = Math.min(event.clientX + 14, window.innerWidth - tipRect.width - 8);
    const top = event.clientY + 14 + tipRect.height > window.innerHeight ? event.clientY - tipRect.height - 10 : event.clientY + 14;
    tip.style.left = Math.max(4, left) + "px";
    tip.style.top = Math.max(4, top) + "px";
  };
  const hideTip = () => {
    if (!tipRow) return;
    tip.style.display = "none";
    tipRow = null;
  };

  // --- rows ----------------------------------------------------------------------------
  // Only the rows in view (plus a margin) exist in the DOM: a 15,000-activity schedule
  // draws as fast as a small one. Events are handled once per column, not per row.
  const BUFFER = 40, MARGIN = 10; // rows drawn above and below the visible ones; drawn again when fewer than MARGIN are left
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
  const linkSvg = svgElement("svg", "links");
  gridColumn.append(gridLayer);
  const labelLayer = element("div", "layer labels");
  timelineColumn.append(gridLines, timeLayer, linkSvg, labelLayer);

  const toggle = (row) => {
    if (!children.has(row.id) || mode() !== "wbs") return; // the other modes draw their rows open
    if (open.has(row.id)) open.delete(row.id); else open.add(row.id);
    render();
  };

  let pickedId = payload.selected; // the row picked: marked at the click, before the page has answered
  // the opening both columns share: its class (the row's kind, "sel" when picked), place and data-i
  // a WBS row is shaded by its level when the page asks for P6's bands (gantt.css .band0 to .band4)
  const rowShell = (className, row, index) => {
    let classes = className + " " + row.kind;
    if (row.id === pickedId) classes += " sel";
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
  // where the longest path runs under each WBS row: the spans of the activities below it, joined
  const PATH_GAP_MS = 4 * DAY_MS; // a weekend between two activities does not cut the line
  const pathSpans = new Map();
  for (const row of rows) {
    if (!row.path || !isDated(row)) continue;
    for (const id of ancestorsOf(row.id).slice(1)) {
      if (!pathSpans.has(id)) pathSpans.set(id, []);
      pathSpans.get(id).push([row.startMs, row.finishMs]);
    }
  }
  for (const [id, spans] of pathSpans) pathSpans.set(id, mergedSpans(spans, PATH_GAP_MS));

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

  const chart = { pixelX, sequence, pathSpans, compareLabel: payload.compareLabel, moved };
  const timelineRow = (row, index) => {
    const shell = rowShell("trow", row, index);
    shell.append(...timelineMarks(row, chart));
    return shell;
  };

  const overview = ganttOverview(scroll);
  if (payload.timeline) main.insertBefore(overview.node, panel);

  // --- links ---------------------------------------------------------------------------
  const linkKey = (link) => link.from + " " + link.to + " " + link.type;
  const touchesSelected = (link) => selectedTask !== null && (link.from === selectedTask || link.to === selectedTask);
  const isLinkShown = (link) => {
    if (linkKey(link) === host.xsFocus || touchesSelected(link) || isInSequence(link)) return true;
    if (mode() === "driving" && link.isDriving && !link.change) return true;
    return linkChoice()[2](link);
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
  // the label of a link beside its longest vertical run, moved up or down until it covers no other one
  const placeLabel = (link, middle, placed) => {
    const text = (CHANGE_MARKS[link.change] || "") + link.label;
    const labelPx = text.length * 7 + 14;
    const left = middle.x + 6 + labelPx < timelinePx ? middle.x + 6 : Math.max(0, middle.x - 6 - labelPx);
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
  // the links of the row under the pointer, the others stepping back
  const lightLinks = (index) => {
    let isAny = false;
    for (const { rowsCrossed, nodes } of routedLinks) {
      if (!nodes.length) continue; // out of sight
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
    for (const { link, corners, rowsCrossed, nodes } of routedLinks) {
      nodes.length = 0;
      if (rowsCrossed[1] < firstIndex || rowsCrossed[0] > lastIndex) continue; // crosses no drawn row
      const isFocus = linkKey(link) === host.xsFocus;
      const isDashed = !link.isDriving && link.change !== "deleted" && payload.isDrivingKnown;
      const family = link.change || (isInSequence(link) ? "seq" : linkFamily(link));
      const classes = "link " + family + (isDashed ? " dashed" : "") + (isFocus ? " focus" : "");
      const line = svgElement("path", classes, { d: roundedPath(corners) });
      const middle = middleOf(corners);
      nodes.push(line, svgElement("path", "head " + family, { d: arrowHead(corners) }));
      if (link.change === "deleted") {
        nodes.push(svgElement("path", "link deleted", { d: `M${middle.x - 4},${middle.y - 4} l8,8 m0,-8 l-8,8` }));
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
  // drawn in when they appear, not at each scroll nor when the page answers a click with the same ones
  let areLinksNew = host.xsLinksDrawn !== links.length;
  host.xsLinksDrawn = links.length;
  const drawIn = (line, isDashed) => {
    if (isDashed) { animate(line, [{ opacity: 0 }, { opacity: 1 }], 500); return; }
    linkSvg.append(line); // measured in the page
    const length = line.getTotalLength();
    animate(line, [{ strokeDasharray: `0 ${length}` }, { strokeDasharray: `${length} 0` }], 600);
  };

  // rows from firstIndex to lastIndex (inclusive) that the scroll position shows, with `margin` rows around
  const windowRows = (margin) => {
    const top = scroll.scrollTop - body.offsetTop;
    const firstIndex = Math.max(0, Math.floor(top / payload.rowPx) - margin);
    const lastIndex = Math.min(shown.length - 1, Math.ceil((top + scroll.clientHeight) / payload.rowPx) + margin);
    return [firstIndex, lastIndex];
  };
  const isWindowDrawn = () => {
    const [firstIndex, lastIndex] = windowRows(MARGIN);
    return firstIndex >= drawn[0] && lastIndex <= drawn[1];
  };

  const rowNodes = new Map(); // index -> the nodes of the row drawn there, one per column
  const dropRows = (isDropped) => {
    for (const [index, nodes] of rowNodes) {
      if (!isDropped(index)) continue;
      for (const node of nodes) node.remove();
      rowNodes.delete(index);
    }
  };
  // the rows of the window not drawn yet, in their order: over or under those already there
  const addRows = (firstIndex, lastIndex) => {
    const over = [], under = [];
    const firstDrawn = rowNodes.size ? Math.min(...rowNodes.keys()) : 0;
    for (let index = firstIndex; index <= lastIndex; index++) {
      if (rowNodes.has(index)) continue;
      const nodes = [gridRow(shown[index], index)];
      if (payload.timeline) nodes.push(timelineRow(shown[index], index));
      for (const node of nodes) slideRow(node, shown[index], index);
      rowNodes.set(index, nodes);
      (index < firstDrawn ? over : under).push(nodes);
    }
    [gridLayer, timeLayer].forEach((layer, column) => {
      layer.prepend(...over.map((nodes) => nodes[column]).filter(Boolean));
      layer.append(...under.map((nodes) => nodes[column]).filter(Boolean));
    });
  };
  const drawWindow = (force) => {
    if (!force && isWindowDrawn()) return;
    const [firstIndex, lastIndex] = windowRows(BUFFER);
    drawn = [firstIndex, lastIndex];
    dropRows((index) => force || index < firstIndex || index > lastIndex);
    addRows(firstIndex, lastIndex);
    placeBefore = null;
    drawLinks(firstIndex, lastIndex);
  };

  // The scroller's height for the rows drawn. The horizontal scrollbar, when the timeline scrolls, takes
  // its thickness from the rows, so it is added: measured on the scroller, 0 when there is none. The
  // bar wraps on a narrow page: what stands around the rows is measured too. The column beside the rows
  // asks for SIDE_MIN_PX. In full screen the chart has the window's height (gantt.css).
  const SIDE_MIN_PX = 420;
  const fitHeight = (rowsPx) => {
    // with no row the first-paint height stays: it leaves the room the "no activity" notice needs
    if (!shown.length) return;
    const scrollbarPx = scroll.offsetHeight - scroll.clientHeight - 2 * scroll.clientTop;
    const aroundRowsPx = root.offsetHeight - scroll.offsetHeight + scroll.querySelector(".head").offsetHeight + 2 * scroll.clientTop;
    root.style.height = Math.min(payload.maxHeight, aroundRowsPx + Math.max(rowsPx + scrollbarPx, sideShown() ? SIDE_MIN_PX : 0)) + "px";
  };

  let drawnWidthPx = 0;
  function render() {
    shown = visibleRows();
    const idsBefore = indexById;
    indexById = new Map(shown.map((row, index) => [row.id, index]));
    const areRowsSame = idsBefore.size === indexById.size && shown.every((row, index) => idsBefore.get(row.id) === index);
    if (!areRowsSame) {
      if (idsBefore.size) { areLinksNew = true; placeBefore = idsBefore; }
    }
    const height = shown.length * payload.rowPx;
    showFull();
    gridColumn.style.height = timelineColumn.style.height = height + "px";
    // twice: the view may bring the horizontal scrollbar, or take it away, and with it the vertical one, which
    // changes the room the view was laid out in
    for (let pass = 0; pass < 2; pass++) {
      fitHeight(height); // before the view is applied: the room it measures is the rows'
      overview.show(payload.rowPx); // it takes its width from the scroller's
      applyView();
    }
    fitHeight(height);
    drawnWidthPx = scroll.clientWidth;
    routeLinks(); // on the scale just applied
    showLineLegend();
    const marks = ticksOf(headerScale(), windowStartMs, windowEndMs, pixelX);
    scale.replaceChildren(...scaleNodes(marks, pixelX, timelinePx));
    if (payload.timeline) showScalePicker();
    linkSvg.setAttribute("width", String(timelinePx));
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
      const label = element("div", "now", "Status date");
      label.title = dayText(payload.dataDate) + ": the date the update is statused at (P6 data date). Work before it is actual, work after it is forecast.";
      label.style.left = Math.max(36, Math.min(timelinePx - 36, nowPx)) + "px";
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
    if (areColumnsShown()) columnSet.announce();
    if (payload.timeline) { placeSplitter(); overview.draw(shown, (timeMs) => pixelX(timeMs) / timelinePx); }
    isFirstDraw = false;
  }

  // --- finding a row, the list of changes -----------------------------------------------
  const revealRow = (id) => {
    if (mode() !== "wbs" && !indexById.has(id)) { host.xsMode = "wbs"; showModes(); }
    for (const ancestor of ancestorsOf(id).slice(1)) open.add(ancestor);
  };
  // the next render moves the timeline to an activity that starts out of its view
  const centreOnStart = (row) => {
    if (!payload.timeline || row.startMs === null) return;
    const startPx = pixelX(row.startMs) - scroll.scrollLeft;
    if (startPx >= 0 && startPx < timelineViewPx()) return;
    host.xsCentreMs = row.startMs;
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
    centreOnStart(matches[matchIndex]);
    render();
    goToRow(matches[matchIndex].id);
  });

  // --- beside the chart: the task picked, or the changes (gantt_side.js) -------------------------
  if (payload.task && host.xsSideFor !== payload.task.code) host.xsSide = "task"; // a task just picked shows itself
  host.xsSideFor = payload.task ? payload.task.code : null;
  function sideShown() {
    if (host.xsSide === "task" && payload.task) return "task";
    return host.xsSide === "changes" && payload.hasLogic ? "changes" : null;
  }
  const setSide = (name) => {
    host.xsSide = name;
    showSide();
    render();
  };
  const goToChange = (link) => {
    host.xsFocus = linkKey(link);
    revealRow(link.from);
    revealRow(link.to);
    areLinksNew = true;
    centreOnStart(byId.get(link.to));
    render();
    goToRow(link.to);
  };
  const taskActions = {
    openTask: (code) => setTriggerValue("opened", code),
    trace: () => askTrace(payload.task.code, false),
    showHistory: () => askTrace(payload.task.code, true),
    close: () => setSide(null),
  };
  const showSide = () => {
    const side = sideShown();
    panel.style.display = side ? "" : "none";
    main.classList.toggle("with-side", Boolean(side));
    panel.setAttribute("aria-label", side === "task" ? "Task picked" : "Changed relationships");
    if (panelButton) panelButton.setAttribute("aria-pressed", String(side === "changes"));
    if (side === "task") panel.replaceChildren(...taskSheet(payload.task, taskActions));
    if (side === "changes") panel.replaceChildren(...changeList(changedLinks, byId, payload.logicSince, goToChange));
  };

  // the click answered at once: the row marked, its sheet opened; its relationships come with the page's answer
  const markPicked = (row) => {
    pickedId = row.id;
    for (const node of body.querySelectorAll(".sel")) node.classList.remove("sel");
    for (const node of body.querySelectorAll(`[data-i="${indexById.get(row.id)}"]`)) node.classList.add("sel");
    host.xsSide = "task";
    main.classList.add("with-side");
    panel.style.display = "";
    panel.replaceChildren(...pendingSheet(row));
  };

  const empty = element("div", "empty", "No task matches the filters.");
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
  // held, the row of a task opens Trace Logic on it; the sheet beside the chart has a button that does the same
  const taskAt = (event) => {
    const row = shown[rowIndexAt(event)];
    return payload.timeline && row && row.kind === "task" ? row : null;
  };
  onLongPress(body, taskAt, (row) => {
    askTrace(row.code, false);
    if (row.id !== payload.selected) setTriggerValue("picked", row.id);
  });
  body.addEventListener("click", (event) => {
    const index = rowIndexAt(event);
    if (index < 0) return;
    const row = shown[index];
    host.xsFound = null;
    if (row.kind !== "task") { toggle(row); return; }
    if (row.id === payload.selected) setSide("task"); // its sheet was closed: open again
    else markPicked(row);
    setTriggerValue("picked", row.id);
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
    rememberCentre();
    host.xsScroll = scroll.scrollTop;
    overview.placeFrame();
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => { pending = false; drawWindow(false); });
  });
  // The page's width, and the vertical scrollbar, which the browser removes after the height is set:
  // either one moves the middle of the view, so the view is drawn again.
  // A scroller replaced by a newer drawing is out of the page: it must not draw over it.
  const widthObserver = new ResizeObserver(() => {
    if (scroll.isConnected && scroll.clientWidth !== drawnWidthPx) render();
  });
  widthObserver.observe(scroll);

  // the row picked, brought among the rows in sight when it is not, one row from their top
  function showSelected() {
    const selectedIndex = indexById.get(payload.selected);
    const selectedPx = selectedIndex * payload.rowPx;
    const rowsPx = scroll.clientHeight - header.offsetHeight;
    if (selectedIndex > 1 && (selectedPx < scroll.scrollTop || selectedPx + payload.rowPx > scroll.scrollTop + rowsPx)) {
      scroll.scrollTop = (selectedIndex - 1) * payload.rowPx;
    }
  }
  const scrollBefore = host.xsScroll || 0;
  showSide();
  render();
  host.xsDates = new Map(rows.map((row) => [row.id, [row.startMs, row.finishMs]]));
  // the rows stay where the viewer left them; the row picked is brought into view when it is not
  scroll.scrollTop = scrollBefore;
  showSelected();
  drawWindow(false);
  return () => {
    widthObserver.disconnect();
    window.removeEventListener("scroll", hideTip);
  };
}
