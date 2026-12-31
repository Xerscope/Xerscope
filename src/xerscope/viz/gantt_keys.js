// The rows of the Gantt from the keyboard, as the treegrid of the WAI-ARIA Authoring Practices, the rows alone
// taking the focus (WCAG 2.2 SC 2.1.1 and 4.1.2): one tab stop; Up, Down, Home and End move; Right opens a branch
// or goes into it; Left closes it or goes to the parent; Enter and Space do what a click does. Rows are drawn by
// window, so the grid keeps the focus and aria-activedescendant names the row. Put before gantt.js in the same
// module.

const rowId = (index) => "xs-row-" + index;

// `state`: { index, level, isOpen (null: no branch), isSelected (null: not picked from the rows) }
function describeRow(node, { index, level, isOpen, isSelected }) {
  node.id = rowId(index);
  withAttributes(node, { role: "row", "aria-rowindex": index + 1, "aria-level": level });
  if (isOpen !== null) node.setAttribute("aria-expanded", String(isOpen));
  if (isSelected !== null) node.setAttribute("aria-selected", String(isSelected));
}

// `tree`: what the Gantt shows and does: shownRows(), indexOf(id), parentOf(id), isOpen(row) (null: no branch),
// toggle(row), activate(row), bringIntoSight(index), which draws the row. `host.xsActive`: the id of the row the
// keys are on, `firstId()` before any.
function rowKeys(host, grid, tree, firstId) {
  withAttributes(grid, { role: "treegrid", tabindex: "0", "aria-label": "Tasks and WBS" });
  // the row kept, or the nearest one above it still shown when its branch was closed
  const activeIndex = () => {
    for (let id = host.xsActive || firstId(); id; id = tree.parentOf(id)) {
      const index = tree.indexOf(id);
      if (index !== undefined) return index;
    }
    return 0;
  };
  const mark = () => {
    grid.setAttribute("aria-rowcount", String(tree.shownRows().length));
    grid.querySelector(".row.active")?.classList.remove("active");
    const node = grid.querySelector("#" + rowId(activeIndex()));
    if (!node) { grid.removeAttribute("aria-activedescendant"); return; }
    node.classList.add("active");
    grid.setAttribute("aria-activedescendant", node.id);
  };
  const moveTo = (index) => {
    const rows = tree.shownRows();
    const within = Math.max(0, Math.min(rows.length - 1, index));
    host.xsActive = rows[within].id;
    tree.bringIntoSight(within);
    mark();
  };
  const toggle = (row) => {
    host.xsActive = row.id;
    tree.toggle(row);
  };
  const openOrEnter = (row, index) => {
    if (tree.isOpen(row) === false) toggle(row);
    else if (tree.isOpen(row) && tree.shownRows()[index + 1]?.parent === row.id) moveTo(index + 1);
  };
  const closeOrLeave = (row) => {
    const rows = tree.shownRows();
    if (tree.isOpen(row)) toggle(row);
    // the other modes draw their rows open and do not close them: Left goes up
    if (tree.shownRows() === rows && tree.indexOf(row.parent) !== undefined) moveTo(tree.indexOf(row.parent));
  };
  const activate = (row) => {
    host.xsActive = row.id;
    tree.activate(row);
    mark();
  };
  const KEYS = {
    ArrowDown: (row, index) => moveTo(index + 1),
    ArrowUp: (row, index) => moveTo(index - 1),
    Home: () => moveTo(0),
    End: () => moveTo(tree.shownRows().length - 1),
    ArrowRight: openOrEnter,
    ArrowLeft: closeOrLeave,
    Enter: activate,
    " ": activate,
  };
  grid.addEventListener("keydown", (event) => {
    const rows = tree.shownRows();
    if (!(event.key in KEYS) || !rows.length || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    event.preventDefault(); // not the scroll of the box around the rows
    const index = activeIndex();
    KEYS[event.key](rows[index], index);
  });
  // the row is brought into sight when the keys come to the grid
  grid.addEventListener("focus", () => { if (grid.matches(":focus-visible")) moveTo(activeIndex()); });
  return { mark };
}
