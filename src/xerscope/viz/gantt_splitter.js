// The separator between the grid and the timeline: dragged with a mouse, a pen or a finger; from the
// keyboard, arrows move it, Home narrows the grid to its least, End fits the names; a double click fits the
// names. Put before gantt.js in the same module.
//
// `grid` is what it moves: { widthPx, setPx, leastPx, mostPx, fitNames }, all functions.
const KEY_STEP_PX = 24;

function ganttSplitter(grid) {
  const splitter = element("div", "splitter");
  splitter.tabIndex = 0;
  splitter.setAttribute("role", "separator");
  splitter.setAttribute("aria-orientation", "vertical");
  splitter.setAttribute("aria-label", "Width of the activity columns");
  splitter.title = "Drag to resize, double-click to fit the names";
  const place = (scroll) => {
    splitter.style.left = scroll.offsetLeft + grid.widthPx() + "px";
    splitter.style.top = scroll.offsetTop + "px";
    splitter.style.height = scroll.clientHeight + scroll.clientTop + "px"; // not over the scrollbar under it
    splitter.setAttribute("aria-valuemin", String(grid.leastPx()));
    splitter.setAttribute("aria-valuemax", String(grid.mostPx()));
    splitter.setAttribute("aria-valuenow", String(grid.widthPx()));
  };
  splitter.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    splitter.setPointerCapture(event.pointerId);
    splitter.classList.add("drag");
    const startX = event.clientX;
    const startPx = grid.widthPx();
    let frame = 0;
    const onMove = (moveEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => grid.setPx(startPx + moveEvent.clientX - startX));
    };
    const onUp = () => {
      splitter.classList.remove("drag");
      splitter.removeEventListener("pointermove", onMove);
    };
    splitter.addEventListener("pointermove", onMove);
    splitter.addEventListener("pointerup", onUp, { once: true });
    splitter.addEventListener("pointercancel", onUp, { once: true });
  });
  splitter.addEventListener("dblclick", grid.fitNames);
  splitter.addEventListener("keydown", (event) => {
    const steps = { ArrowLeft: -KEY_STEP_PX, ArrowRight: KEY_STEP_PX };
    if (event.key in steps) grid.setPx(grid.widthPx() + steps[event.key]);
    else if (event.key === "Home") grid.setPx(grid.leastPx());
    else if (event.key === "End") grid.fitNames();
    else return;
    event.preventDefault();
  });
  return { node: splitter, place };
}
