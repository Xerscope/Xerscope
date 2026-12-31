// The tooltip of a row of the Gantt, beside the pointer. Put before gantt.js in the same module.
const tipLines = (row, compareLabel) => {
  const shift = signedText(row.shift_wd, "wd");
  const dates = [["Start", dayText(row.start)], ["Finish", dayText(row.finish)]];
  const done = ["% complete", row.pct === null ? "–" : row.pct + " %"];
  if (row.kind !== "task") {
    return [...dates, done, ["Tasks", row.activities], ...(shift ? [["Finish vs BL (baselined tasks)", shift]] : [])];
  }
  const lines = [...dates, ["Status", row.status], done, ["Total float", row.float_d === null ? "–" : row.float_d + " d"]];
  if (compareLabel) lines.push(["Finish vs " + compareLabel, row.cmp_finish ? shift || "–" : "not in " + compareLabel]);
  return lines;
};

// Beside the pointer, which it follows along its row. It takes the pointer (gantt.css) and Esc dismisses it until
// the pointer changes row (WCAG 2.2 SC 1.4.13).
function rowTip(compareLabel) {
  const node = element("div", "tip");
  let written = null, size = null; // written and measured once per row: the pointer moves far more often
  let dismissed = null, timer = 0;
  const write = (row) => {
    node.replaceChildren(element("div", "title", (row.code ? row.code + "  " : "") + row.name));
    for (const [label, value] of tipLines(row, compareLabel)) node.append(element("div", "line", label + ": " + value));
    node.style.display = "block";
    written = row;
    size = node.getBoundingClientRect();
  };
  const showAt = (row, clientX, clientY) => {
    if (row !== written) write(row);
    const isUnder = clientY + 14 + size.height <= window.innerHeight;
    placeAt(node, {
      left: Math.max(4, Math.min(clientX + 14, window.innerWidth - size.width - 8)),
      top: Math.max(4, isUnder ? clientY + 14 : clientY - size.height - 10),
    });
  };
  const keep = () => clearTimeout(timer);
  const hide = () => {
    keep();
    if (!written) return;
    node.style.display = "none";
    written = null;
  };
  const show = (row, { clientX, clientY }) => {
    keep();
    if (row === dismissed) return;
    dismissed = null;
    if (!written || row === written) showAt(row, clientX, clientY);
    else timer = setTimeout(showAt, TIP_REST_MS, row, clientX, clientY);
  };
  // the pointer left the rows, or the tooltip: gone unless it comes back
  const leave = () => {
    keep();
    dismissed = null;
    timer = setTimeout(hide, TIP_REST_MS);
  };
  // whether there was a tooltip to close
  const dismiss = () => {
    if (!written) return false;
    dismissed = written;
    hide();
    return true;
  };
  node.addEventListener("mouseenter", keep);
  node.addEventListener("mouseleave", leave);
  node.addEventListener("click", hide); // over a row it hides: a click gets it out of the way
  wheelThrough(node, hide);
  return { node, show, hide, leave, dismiss };
}
