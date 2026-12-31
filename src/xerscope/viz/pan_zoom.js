// A sheet larger than its view: dragged from anywhere, zoomed with the wheel; the arrow keys, + and −
// do the same from the keyboard (WCAG 2.2 SC 2.1.1). Keys do not stand in for a drag with a pointer (SC 2.5.7):
// the caller gives buttons (moveHalfView, zoomBy). Put before the scripts that use it (viz/gantt.py:
// component_assets).
const LEAST_SCALE = 0.1, MOST_SCALE = 2, DRAG_PX = 5, KEY_PAN_PX = 60;
const ZOOM_STEP = 1.25; // one press of a button or a key

// `place` ({ x, y, scale }) is the sheet's corner in the view and its scale; kept by the caller, who draws again
function panZoom(view, sheet, place, onMove) {
  const apply = () => {
    sheet.style.transform = `translate(${place.x}px, ${place.y}px) scale(${place.scale})`;
    onMove(place);
  };
  const panBy = (dx, dy) => { place.x += dx; place.y += dy; apply(); };
  // `x`, `y`: -1, 0 or 1, the way the sheet slides
  const moveHalfView = (x, y) => panBy((x * view.clientWidth) / 2, (y * view.clientHeight) / 2);
  // the point of the view (`atX`, `atY`), its middle by default, stays where it is
  const zoomBy = (factor, atX = view.clientWidth / 2, atY = view.clientHeight / 2) => {
    const scale = Math.max(LEAST_SCALE, Math.min(MOST_SCALE, place.scale * factor));
    const ratio = scale / place.scale;
    Object.assign(place, { x: atX - (atX - place.x) * ratio, y: atY - (atY - place.y) * ratio, scale });
    apply();
  };
  // `box`, in the sheet's own px, in the middle of the view
  const centreOn = (box) => {
    place.x = view.clientWidth / 2 - (box.x + box.width / 2) * place.scale;
    place.y = view.clientHeight / 2 - (box.y + box.height / 2) * place.scale;
    apply();
  };
  const scaleToFit = (box) => Math.max(LEAST_SCALE, Math.min(1, view.clientWidth / box.width, view.clientHeight / box.height));
  const fit = (box) => { place.scale = scaleToFit(box); centreOn(box); };

  const zoomAtPointer = ({ clientX, clientY, deltaY }) => {
    const at = view.getBoundingClientRect();
    zoomBy(Math.exp(-deltaY * 0.0015), clientX - at.left, clientY - at.top);
  };
  view.addEventListener("wheel", (event) => {
    event.preventDefault();
    zoomAtPointer(event);
  }, { passive: false });

  let last = null, isDragged = false;
  view.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    last = [event.clientX, event.clientY];
    isDragged = false;
  });
  view.addEventListener("pointermove", (event) => {
    if (!last) return;
    const [dx, dy] = [event.clientX - last[0], event.clientY - last[1]];
    if (!isDragged && Math.hypot(dx, dy) < DRAG_PX) return; // a click trembles
    if (!isDragged) view.setPointerCapture(event.pointerId);
    isDragged = true;
    view.classList.add("drag");
    last = [event.clientX, event.clientY];
    panBy(dx, dy);
  });
  const drop = () => { last = null; view.classList.remove("drag"); };
  view.addEventListener("pointerup", drop);
  view.addEventListener("pointercancel", drop);
  view.addEventListener("click", (event) => { // the end of a drag that started on a card is not a click on it
    if (isDragged) event.stopPropagation();
    isDragged = false;
  }, { capture: true });

  const KEYS = {
    ArrowLeft: () => panBy(KEY_PAN_PX, 0), ArrowRight: () => panBy(-KEY_PAN_PX, 0),
    ArrowUp: () => panBy(0, KEY_PAN_PX), ArrowDown: () => panBy(0, -KEY_PAN_PX),
    "+": () => zoomBy(ZOOM_STEP), "=": () => zoomBy(ZOOM_STEP), "-": () => zoomBy(1 / ZOOM_STEP),
  };
  view.addEventListener("keydown", (event) => {
    if (!(event.key in KEYS) || event.ctrlKey || event.metaKey || event.altKey) return;
    KEYS[event.key]();
    event.preventDefault();
  });
  // what the keyboard reaches out of the view comes into it
  view.addEventListener("focusin", (event) => {
    if (event.target === view || !event.target.matches(":focus-visible")) return;
    const box = event.target.getBoundingClientRect(), frame = view.getBoundingClientRect();
    const missing = (start, end, from, to) => (start < from ? from - start + 20 : end > to ? to - end - 20 : 0);
    panBy(missing(box.left, box.right, frame.left, frame.right), missing(box.top, box.bottom, frame.top, frame.bottom));
  });
  return { apply, moveHalfView, zoomBy, zoomAtPointer, centreOn, scaleToFit, fit };
}
