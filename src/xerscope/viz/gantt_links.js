// The relationships drawn over the Gantt's timeline: the line of each, its arrow, its label. gantt.js says which
// ones and where they run. Put before gantt.js in the same module.

// `look`: { isDrivingKnown, familyOf, isFocus, isLabelled }, what a link is drawn as
function linkLayer(look) {
  const svg = svgElement("svg", "links");
  const labels = element("div", "layer labels");
  let routed = []; // [{ link, corners, rowsCrossed, nodes }], the nodes of those drawn

  // the label of a link beside its longest vertical run, moved up or down until it covers no other one
  const placedLabel = (link, middle, placed) => {
    const text = (CHANGE_MARKS[link.change] || "") + link.label;
    const labelPx = text.length * 7 + 14;
    const isRoom = middle.x + 6 + labelPx < svg.width.baseVal.value;
    const left = isRoom ? middle.x + 6 : Math.max(0, middle.x - 6 - labelPx);
    for (const offset of [0, 20, -20, 40, -40, 60, -60]) {
      const top = middle.y - 9 + offset;
      const isTaken = placed.some((other) => Math.abs(other.top - top) < 19 && left < other.left + other.px && other.left < left + labelPx);
      if (isTaken || top < 0) continue;
      placed.push({ left, top, px: labelPx });
      return placeAt(element("div", "link-label " + linkFamily(link), text), { left, top });
    }
    return null; // no room: the list of changes has it
  };
  const drawIn = (line, isDashed) => {
    if (isDashed) { animate(line, [{ opacity: 0 }, { opacity: 1 }], 500); return; }
    svg.append(line); // measured in the page
    const length = line.getTotalLength();
    animate(line, [{ strokeDasharray: `0 ${length}` }, { strokeDasharray: `${length} 0` }], 600);
  };
  const linkNodes = ({ link, corners }, middle, isDashed) => {
    const family = look.familyOf(link);
    const line = svgElement("path", `link ${family}${isDashed ? " dashed" : ""}${look.isFocus(link) ? " focus" : ""}`, { d: roundedPath(corners) });
    const nodes = [line, svgElement("path", "head " + family, { d: arrowHead(corners) })];
    if (link.change === "deleted") {
      nodes.push(svgElement("path", "link deleted", { d: `M${middle.x - 4},${middle.y - 4} l8,8 m0,-8 l-8,8` }));
    }
    return nodes;
  };

  const setRoutes = (routes, widthPx, heightPx) => {
    routed = routes;
    withAttributes(svg, { width: widthPx, height: heightPx });
  };
  // those that cross a row from `firstIndex` to `lastIndex`; `areNew`: drawn in, not just there
  const draw = (firstIndex, lastIndex, areNew) => {
    const lines = [], texts = [], placed = [];
    for (const route of routed) {
      const { link, corners, rowsCrossed } = route;
      route.nodes = [];
      if (rowsCrossed[1] < firstIndex || rowsCrossed[0] > lastIndex) continue;
      const middle = middleOf(corners);
      const isDashed = !link.isDriving && link.change !== "deleted" && look.isDrivingKnown;
      route.nodes = linkNodes(route, middle, isDashed);
      lines.push(...route.nodes);
      if (link.label && look.isLabelled(link)) texts.push(placedLabel(link, middle, placed));
      if (areNew) drawIn(route.nodes[0], isDashed);
    }
    svg.replaceChildren(...lines);
    labels.replaceChildren(...texts.filter(Boolean));
    if (areNew) animate(labels, [{ opacity: 0 }, { opacity: 1 }], 500);
  };
  // the links of the row under the pointer, the others stepping back
  const light = (index) => {
    let isAny = false;
    for (const { rowsCrossed, nodes } of routed) {
      if (!nodes.length) continue; // out of sight
      const isLit = index >= 0 && rowsCrossed.includes(index);
      isAny ||= isLit;
      for (const node of nodes) node.classList.toggle("lit", isLit);
    }
    svg.classList.toggle("lighting", isAny);
  };
  return { svg, labels, setRoutes, draw, light };
}
