// A press held on something does more than a click. The same is always offered by a button, for the keyboard
// and for who cannot hold (WCAG 2.5.1). Put before the scripts that use it (viz/gantt.py: component_assets).
const LONG_PRESS_MS = 500, STILL_PX = 8;

// `targetOf(event)` gives what is pressed, or null; the click that ends a held press is not one
function onLongPress(node, targetOf, action) {
  let timer = 0, start = null, isHeld = false;
  const stop = () => { clearTimeout(timer); start = null; };
  node.addEventListener("pointerdown", (event) => {
    stop();
    isHeld = false;
    const target = event.button === 0 ? targetOf(event) : null;
    if (!target) return;
    start = [event.clientX, event.clientY];
    timer = setTimeout(() => { isHeld = true; action(target); }, LONG_PRESS_MS);
  });
  node.addEventListener("pointermove", (event) => {
    if (start && Math.hypot(event.clientX - start[0], event.clientY - start[1]) > STILL_PX) stop();
  });
  for (const type of ["pointerup", "pointercancel", "pointerleave"]) node.addEventListener(type, stop);
  node.addEventListener("contextmenu", (event) => { if (isHeld) event.preventDefault(); }); // a held touch opens it
  node.addEventListener("click", (event) => {
    if (!isHeld) return;
    isHeld = false;
    event.stopPropagation();
  }, { capture: true });
}
