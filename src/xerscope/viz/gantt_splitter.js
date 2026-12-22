// A separator the viewer moves to set a width: between the grid and the timeline, and at the edge of each
// column. Dragged with a mouse, a pen or a finger; from the keyboard, arrows move it, Home gives the least
// width, End what a double click gives. Put before gantt.js in the same module.
//
// `part` is what it sizes: { label, help, widthPx, setPx, leastPx, mostPx, reset, turn }. The first two are
// texts, `turn` is 1 when the part is at the left of the separator, -1 at its right, the others are functions.
const KEY_STEP_PX = 24;

function widthSeparator(part) {
  const splitter = element("div", "splitter");
  splitter.tabIndex = 0;
  splitter.setAttribute("role", "separator");
  splitter.setAttribute("aria-orientation", "vertical");
  splitter.setAttribute("aria-label", part.label);
  splitter.title = part.help;
  const announce = () => {
    splitter.setAttribute("aria-valuemin", String(part.leastPx()));
    splitter.setAttribute("aria-valuemax", String(part.mostPx()));
    splitter.setAttribute("aria-valuenow", String(part.widthPx()));
  };
  const resize = (px) => { part.setPx(px); announce(); };
  splitter.addEventListener("focus", announce);
  splitter.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    splitter.setPointerCapture(event.pointerId);
    splitter.classList.add("drag");
    const startX = event.clientX;
    const startPx = part.widthPx();
    let frame = 0;
    const onMove = (moveEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => resize(startPx + part.turn * (moveEvent.clientX - startX)));
    };
    const onUp = () => {
      splitter.classList.remove("drag");
      splitter.removeEventListener("pointermove", onMove);
    };
    splitter.addEventListener("pointermove", onMove);
    splitter.addEventListener("pointerup", onUp, { once: true });
    splitter.addEventListener("pointercancel", onUp, { once: true });
  });
  splitter.addEventListener("dblclick", part.reset);
  splitter.addEventListener("keydown", (event) => {
    const steps = { ArrowLeft: -KEY_STEP_PX, ArrowRight: KEY_STEP_PX };
    if (event.key in steps) resize(part.widthPx() + part.turn * steps[event.key]);
    else if (event.key === "Home") resize(part.leastPx());
    else if (event.key === "End") part.reset();
    else return;
    event.preventDefault();
  });
  return { node: splitter, announce };
}
