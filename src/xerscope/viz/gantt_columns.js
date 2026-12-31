// The grid's columns after the name: their widths, what they hold, and the handle at the left edge of each
// header. A handle sets the width of the column at its right; the name takes the rest, so the grid keeps its
// width. Put before gantt.js in the same module.
const COLUMN_PX = { number: 84, date: 98 }; // a column's width until the viewer sets one
const LEAST_COLUMN_PX = 52, LEAST_NAME_PX = 58; // LEAST_NAME_PX: what the columns leave to the name
// what a column holds, in the words of the planner's standards: the header's tooltip
const COLUMN_HELP = {
  float_d: "Total float (TF): how long the task can slip before it misses a date to hold (the project finish, its Must Finish By or a constraint), in working days of its calendar. Negative float is counted by P6 Check Schedule (P6-14); more than 44 wd by DECM 06A211a.",
  start: "Start: the actual start when the task has started, else the start P6 scheduled.",
  finish: "Finish: the actual finish when the task is complete, else the finish P6 scheduled.",
  pct: "% complete: the progress the update reports (P6 Activity % Complete). The full part of a bar is the part done.",
};

// `kept`: { column key: px }, the widths the viewer set, kept by the caller from one drawing to the next.
// `gridPx`: the grid's width; `onResize`: called once a width has changed
function gridColumns(root, columns, kept, gridPx, onResize) {
  const widthOf = (column) => kept[column.key] || COLUMN_PX[column.kind];
  const totalPx = () => columns.reduce((total, column) => total + widthOf(column), 0);
  const apply = () => {
    root.style.setProperty("--cols", ["1fr", ...columns.map((column) => widthOf(column) + "px")].join(" "));
    root.style.setProperty("--cols-px", totalPx() + "px"); // the grid alone, scrolled sideways, is as wide
  };
  const mostPx = (column) => Math.max(LEAST_COLUMN_PX, gridPx() - LEAST_NAME_PX - (totalPx() - widthOf(column)));
  const setPx = (column, px) => {
    kept[column.key] = Math.round(Math.min(mostPx(column), Math.max(LEAST_COLUMN_PX, px)));
    apply();
    onResize();
  };
  const handle = (column) => widthSeparator({
    label: `Width of the column ${column.label}`,
    help: "Drag to resize the column, double-click for its first width",
    turn: -1, // the column is at the right of its handle: a drag to the left widens it
    widthPx: () => widthOf(column),
    setPx: (px) => setPx(column, px),
    leastPx: () => LEAST_COLUMN_PX,
    mostPx: () => mostPx(column),
    reset: () => setPx(column, COLUMN_PX[column.kind]),
  });
  const separators = [];
  const header = (column) => {
    const node = element("div", null);
    const separator = handle(column);
    separator.node.classList.add("column");
    separators.push(separator);
    node.append(separator.node, element("span", null, column.label));
    if (COLUMN_HELP[column.key]) node.title = COLUMN_HELP[column.key];
    return node;
  };
  apply();
  // their widths for a screen reader, once the grid is laid out: a separator must say its value before any focus
  const announce = () => { for (const separator of separators) separator.announce(); };
  return { totalPx, headers: () => columns.map(header), announce };
}
