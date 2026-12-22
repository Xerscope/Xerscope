// Every row shown, on one narrow column beside the chart: a frame marks the rows on screen, a click or a
// drag goes there. Drawn on a canvas, so that thousands of rows cost one node. Put before gantt.js in the
// same module.
function ganttOverview(scroll) {
  const node = element("div", "overview");
  node.title = "All the rows: click or drag to go there";
  node.setAttribute("aria-hidden", "true"); // the rows themselves scroll from the keyboard
  const picture = element("canvas");
  const frame = element("i");
  const pathInk = element("b", "path-ink"); // the canvas reads its colours from the page's
  const restInk = element("b", "rest-ink");
  node.append(picture, frame, pathInk, restInk);

  const goThere = (event) => {
    const share = (event.clientY - node.getBoundingClientRect().top) / node.clientHeight;
    scroll.scrollTop = share * scroll.scrollHeight - scroll.clientHeight / 2;
  };
  node.addEventListener("pointerdown", (event) => { node.setPointerCapture(event.pointerId); goThere(event); });
  node.addEventListener("pointermove", (event) => { if (event.buttons) goThere(event); });

  const placeFrame = () => {
    const scale = node.clientHeight / Math.max(1, scroll.scrollHeight);
    frame.style.top = scroll.scrollTop * scale + "px";
    frame.style.height = scroll.clientHeight * scale + "px";
  };
  // off when every row is in sight
  const show = (rowPx) => { node.classList.toggle("off", scroll.scrollHeight <= scroll.clientHeight + rowPx); };
  const draw = (rows, xShare) => {
    if (node.classList.contains("off")) return;
    const ratio = window.devicePixelRatio || 1;
    picture.width = node.clientWidth * ratio;
    picture.height = node.clientHeight * ratio;
    const pen = picture.getContext("2d");
    const inks = { path: getComputedStyle(pathInk).color, rest: getComputedStyle(restInk).color };
    const rowHeight = picture.height / rows.length;
    rows.forEach((row, index) => {
      if (row.kind !== "task" || !isDated(row)) return;
      const left = xShare(row.startMs) * picture.width;
      pen.fillStyle = row.path ? inks.path : inks.rest;
      pen.fillRect(left, index * rowHeight, Math.max(2, xShare(row.finishMs) * picture.width - left), Math.max(1, Math.min(2 * ratio, rowHeight * 0.6)));
    });
    placeFrame();
  };
  return { node, show, draw, placeFrame };
}
