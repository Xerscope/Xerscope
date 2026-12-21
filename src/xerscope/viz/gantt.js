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
  root.style.setProperty("--Normal", palette.Normal);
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
  const windowStartMs = timestampMs(payload.projectWindow[0]);
  const windowEndMs = timestampMs(payload.projectWindow[1]);
  let timescale = payload.timescale;
  let pxPerDay = 1;
  let timelinePx = 1;
  if (host.xsCentreFor !== payload.dataDate) host.xsCentreMs = timestampMs(payload.dataDate);
  host.xsCentreFor = payload.dataDate;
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
      name.replaceChildren(element("span", "toggle", "▸"), element("span", "code", row.code), element("span", "text", row.name));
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
  const applyGridWidth = () => {
    root.classList.toggle("whole", isWhole());
    root.style.setProperty("--grid-w", gridWidthCss());
  };
  // the part of the scroller the timeline sees: the grid, fixed at the left, takes the rest
  const timelineViewPx = () => Math.max(1, Math.floor(scroll.clientWidth - gridColumn.getBoundingClientRect().width));
  // The scale's density, and the timeline's width: the scale's px per day, or more when the project
  // would not fill what the grid leaves (the Project scale is that alone: it fits, nothing scrolls).
  const applyScale = () => {
    timescale = isWhole() ? "project" : payload.timescale;
    const days = Math.max(1, (windowEndMs - windowStartMs) / DAY_MS);
    timelinePx = Math.max(timelineViewPx(), Math.round((SCALES[timescale].pxPerDay || 0) * days));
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
    showWholeProjectButton();
  };

  const openEverything = () => { for (const id of children.keys()) open.add(id); };
  const setGridPx = (px) => {
    host.xsGridPx = clampGridPx(px);
    render();
  };
  const fitNames = () => setGridPx(namesFitPx());
  // "Whole project": every branch open, the grid down to the names (no number column), the
  // timeline fitted to the project; a second click brings back the branches and width the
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
  const toggleWholeProject = () => {
    if (isWhole()) stopWholeProject(); else startWholeProject();
    render();
  };
  if (payload.timeline) {
    measureWbsLabels();
    if (isWhole()) openEverything(); // a rerun brings the page's branches back: the view stays whole
    if (document.fonts) document.fonts.ready.then(() => { measureWbsLabels(); render(); });
  }

  const visibleRows = () => {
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
  const toolbar = element("div", "toolbar");
  const button = (label, onClick) => {
    const buttonElement = element("button", null, label);
    buttonElement.type = "button";
    buttonElement.addEventListener("click", onClick);
    toolbar.append(buttonElement);
    return buttonElement;
  };
  button("Collapse all", () => { open.clear(); render(); });
  button("Expand all", () => { openEverything(); render(); });
  if (payload.timeline) {
    wholeButton = button("Whole project", toggleWholeProject);
    wholeButton.title = "Every branch open, the names only, the timeline over the whole project.";
    button("Fit names", fitNames).title = "Widen the activity columns to the longest name. Drag the separator to set any width.";
  }
  toolbar.append(element("span", "sep"), element("span", "label", "Level"));
  for (let level = 1; level <= Math.min(maxDepth + 1, 6); level++) {
    button(String(level), () => {
      open.clear();
      for (const row of rows) if (row.kind === "wbs" && row.depth < level) open.add(row.id);
      render();
    });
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
    const swatch = legendItem(null, category);
    swatch.style.background = palette[category];
  }
  if (payload.compareLabel) legendItem("ring", payload.compareLabel);
  if (payload.dataDate) legendItem("dd", "Data date " + dayText(payload.dataDate));
  toolbar.append(legend);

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
  root.append(toolbar, scroll, tip);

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
    splitter.style.height = scroll.clientHeight + scroll.clientTop + "px"; // not over the scrollbar under it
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
  const pixelX = (timeMs) => ((timeMs - windowStartMs) / DAY_MS) * pxPerDay;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const UPPER_GAP_PX = 70; // the least room a label of the upper tier needs before the next one
  const LOWER_GAP_PX = 26;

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
    const weekStarts = [];
    const first = new Date(windowStartMs);
    const daysToMonday = (8 - first.getUTCDay()) % 7 || 7;
    const firstMondayMs = Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), first.getUTCDate() + daysToMonday);
    for (let timeMs = firstMondayMs; timeMs <= windowEndMs; timeMs += 7 * DAY_MS) weekStarts.push({ timeMs });
    return weekStarts;
  };

  // The one table of scales (viz/gantt.py: TIMESCALES names them): the density in px per day, none for
  // the scale that fits the project in the width, and the two tiers of the header as units of UNITS. A
  // scale is never looser than the room: a project shorter than the width is stretched to it (applyScale).
  // At these densities a quarter, a month and a week are about 120, 120 and 84 px wide, room for a label.
  const SCALES = {
    project: { pxPerDay: null, upper: "year", lower: "month" },
    quarter: { pxPerDay: 1.3, upper: "year", lower: "quarter" },
    month: { pxPerDay: 4, upper: "year", lower: "month" },
    week: { pxPerDay: 12, upper: "month-year", lower: "week" },
  };
  // where each unit starts inside the window, and the label of a start (a Date)
  const UNITS = {
    year: { starts: () => monthStarts().filter((start) => start.month === 0), text: (date) => String(date.getUTCFullYear()) },
    "month-year": { starts: monthStarts, text: (date) => MONTHS[date.getUTCMonth()] + " " + date.getUTCFullYear() },
    quarter: { starts: () => monthStarts().filter((start) => start.month % 3 === 0), text: (date) => "Q" + (Math.floor(date.getUTCMonth() / 3) + 1) },
    month: { starts: monthStarts, text: (date) => MONTHS[date.getUTCMonth()] },
    week: { starts: mondays, text: (date) => String(date.getUTCDate()).padStart(2, "0") },
  };
  const tierTicks = (unitName) => {
    const unit = UNITS[unitName];
    return unit.starts().map((start) => ({ timeMs: start.timeMs, label: unit.text(new Date(start.timeMs)) }));
  };
  // Two tiers, as in P6. The upper one also names the unit the window opens in, unless the next unit
  // starts too soon for that label to be read (it would hide the next one's).
  const ticks = () => {
    const { upper, lower } = SCALES[timescale];
    const top = tierTicks(upper);
    if (!top.length || pixelX(top[0].timeMs) >= UPPER_GAP_PX) {
      top.unshift({ timeMs: windowStartMs, label: UNITS[upper].text(new Date(windowStartMs)) });
    }
    return { top, bottom: tierTicks(lower) };
  };

  const drawScale = ({ top, bottom }) => {
    scale.replaceChildren();
    // the ticks drawn, with their left edge: a label too close to the previous one is left out
    const place = (tickList, className, minGapPx) => {
      const placed = [];
      let lastLeft = -Infinity;
      for (const tick of tickList) {
        const left = pixelX(tick.timeMs);
        if (left - lastLeft < minGapPx) continue; // too close to the previous label
        const node = element("div", className);
        node.append(element("span", null, tick.label));
        node.style.left = left + "px";
        scale.append(node);
        placed.push({ node, left });
        lastLeft = left;
      }
      return placed;
    };
    // an upper label stands for its whole unit: the tick is as wide as the unit, and its label stays at the
    // grid's edge while the unit is in view (gantt.css), so the year or month is read wherever the timeline is
    const units = place(top, "tick tier1", UPPER_GAP_PX);
    units.forEach(({ node, left }, i) => {
      node.style.width = (i + 1 < units.length ? units[i + 1].left : timelinePx) - left + "px";
    });
    place(bottom, "tick tier2", LOWER_GAP_PX);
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
  timelineColumn.append(gridLines, timeLayer, linkSvg);

  const toggle = (row) => {
    if (!children.has(row.id)) return;
    if (open.has(row.id)) open.delete(row.id); else open.add(row.id);
    render();
  };

  // the opening both columns share: its class (the row's kind, "sel" when picked), place and data-i
  // a WBS row is shaded by its level when the page asks for P6's bands (gantt.css .band0 to .band4)
  const rowShell = (className, row, index) => {
    let classes = className + " " + row.kind;
    if (row.id === payload.selected) classes += " sel";
    if (payload.levelBands && row.kind === "wbs") classes += " band" + Math.min(row.depth, 4);
    const shell = element("div", classes);
    shell.style.top = index * payload.rowPx + "px";
    shell.dataset.i = String(index);
    return shell;
  };

  const cellText = (row, column) => {
    const value = row[column.key];
    if (value === null || value === undefined) return "";
    return column.kind === "date" ? dayText(value) : value;
  };

  const gridRow = (row, index) => {
    const shell = rowShell("row cols", row, index);
    const name = element("div", "name");
    name.style.paddingLeft = 8 + row.depth * 16 + "px";
    let arrow = "";
    if (children.has(row.id)) arrow = open.has(row.id) ? "▾" : "▸";
    name.append(element("span", "toggle", arrow));
    if (row.code) name.append(element("span", "code", row.code));
    const text = element("span", "text", row.name);
    text.title = row.name;
    name.append(text);
    shell.append(name, ...columns.map((column) => element("div", "num", cellText(row, column))));
    return shell;
  };

  const box = (className, startMs, endMs) => {
    const node = element("div", className);
    const left = pixelX(startMs);
    node.style.left = left + "px";
    node.style.width = Math.max(2, pixelX(endMs) - left) + "px";
    return node;
  };

  const timelineRow = (row, index) => {
    const shell = rowShell("trow", row, index);
    if (row.kind === "wbs") {
      if (row.startMs !== null && row.finishMs !== null) shell.append(box("summary", row.startMs, row.finishMs));
      return shell;
    }
    if (row.compareStartMs !== null && row.compareFinishMs !== null && !row.milestone) {
      shell.append(box("outline", row.compareStartMs, row.compareFinishMs));
    }
    const colour = palette[row.category] || palette.Normal;
    if (row.milestone) {
      const milestoneMs = row.milestone === "start" ? row.startMs : row.finishMs;
      if (milestoneMs !== null) {
        const diamond = element("div", "diamond");
        diamond.style.left = pixelX(milestoneMs) + "px";
        diamond.style.background = colour;
        shell.append(diamond);
      }
    } else if (row.startMs !== null && row.finishMs !== null) {
      const bar = box("bar", row.startMs, row.finishMs);
      bar.style.background = colour;
      shell.append(bar);
    }
    return shell;
  };

  const drawLinks = (firstIndex, lastIndex) => {
    linkSvg.replaceChildren();
    if (!payload.links.length) return;
    const defs = document.createElementNS(SVG_NAMESPACE, "defs");
    const marker = document.createElementNS(SVG_NAMESPACE, "marker");
    for (const [name, value] of Object.entries({ id: "arrow", markerWidth: "6", markerHeight: "6", refX: "5", refY: "3", orient: "auto" })) marker.setAttribute(name, value);
    const arrowHead = document.createElementNS(SVG_NAMESPACE, "path");
    arrowHead.setAttribute("d", "M0,0 L6,3 L0,6 Z");
    marker.append(arrowHead);
    defs.append(marker);
    linkSvg.append(defs);
    for (const [predecessorId, successorId, linkType] of payload.links) {
      const predecessorIndex = indexById.get(predecessorId);
      const successorIndex = indexById.get(successorId);
      if (predecessorIndex === undefined || successorIndex === undefined) continue;
      if (Math.max(predecessorIndex, successorIndex) < firstIndex || Math.min(predecessorIndex, successorIndex) > lastIndex) continue; // crosses no drawn row
      const predecessor = byId.get(predecessorId);
      const successor = byId.get(successorId);
      const startX = pixelX(linkType === "SS" || linkType === "SF" ? predecessor.startMs : predecessor.finishMs);
      const endX = pixelX(linkType === "FF" || linkType === "SF" ? successor.finishMs : successor.startMs);
      if (!isFinite(startX) || !isFinite(endX)) continue;
      const path = document.createElementNS(SVG_NAMESPACE, "path");
      path.setAttribute("d", `M${startX},${predecessorIndex * payload.rowPx + payload.rowPx / 2} H${startX + 6} V${successorIndex * payload.rowPx + payload.rowPx / 2} H${endX}`);
      path.setAttribute("marker-end", "url(#arrow)");
      linkSvg.append(path);
    }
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
    }
    gridLayer.replaceChildren(...gridRows);
    timeLayer.replaceChildren(...timelineRows);
    drawLinks(firstIndex, lastIndex);
  };

  // The scroller's height for the rows drawn. The horizontal scrollbar, when the timeline scrolls, takes
  // its thickness from the rows, so it is added: measured on the scroller, 0 when there is none. The
  // toolbar wraps on a narrow page: what stands around the rows is measured too, chromePx at least.
  const fitHeight = (rowsPx) => {
    // with no row the first-paint height stays: it leaves the room the "no activity" notice needs
    if (!shown.length) return;
    const scrollbarPx = scroll.offsetHeight - scroll.clientHeight - 2 * scroll.clientTop;
    const aroundRowsPx = root.offsetHeight - scroll.offsetHeight + scroll.querySelector(".head").offsetHeight + 2 * scroll.clientTop;
    root.style.height = Math.min(payload.maxHeight, Math.max(payload.chromePx, aroundRowsPx) + rowsPx + scrollbarPx) + "px";
  };

  let drawnWidthPx = 0;
  function render() {
    shown = visibleRows();
    indexById = new Map(shown.map((row, index) => [row.id, index]));
    const height = shown.length * payload.rowPx;
    gridColumn.style.height = timelineColumn.style.height = height + "px";
    fitHeight(height); // before the view is applied: the room it measures is the rows' (a vertical scrollbar)
    applyView();
    fitHeight(height); // again: the view may have brought the horizontal scrollbar, or taken it away
    drawnWidthPx = scroll.clientWidth;
    const marks = ticks();
    drawScale(marks);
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
      line.style.left = pixelX(timestampMs(payload.dataDate)) + "px";
      line.style.height = height + "px";
      lines.push(line);
    }
    gridLines.replaceChildren(...lines);
    empty.style.display = shown.length ? "none" : "block";
    drawWindow(true);
    if (payload.timeline) placeSplitter();
  }

  const empty = element("div", "empty", "No activity matches the filters.");
  scroll.append(empty);

  // one listener per column: hover, tooltip and folding find their row through data-i
  let hovered = -1;
  const setHover = (index) => {
    if (index === hovered) return;
    for (const node of body.querySelectorAll(".hover")) node.classList.remove("hover");
    hovered = index;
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
    rememberCentre();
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

  render();
  const selectedIndex = indexById.get(payload.selected);
  if (selectedIndex > 1) {
    scroll.scrollTop = (selectedIndex - 1) * payload.rowPx;
    drawWindow(false);
  }
  return () => {
    widthObserver.disconnect();
    window.removeEventListener("scroll", hideTip);
  };
}
