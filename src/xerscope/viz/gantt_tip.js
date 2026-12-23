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

function rowTip(compareLabel) {
  const node = element("div", "tip");
  let written = null, size = null; // written and measured once per row: the pointer moves far more often
  const write = (row) => {
    node.replaceChildren(element("div", "title", (row.code ? row.code + "  " : "") + row.name));
    for (const [label, value] of tipLines(row, compareLabel)) node.append(element("div", "line", label + ": " + value));
    node.style.display = "block";
    written = row;
    size = node.getBoundingClientRect();
  };
  const show = (row, event) => {
    if (row !== written) write(row);
    const isUnder = event.clientY + 14 + size.height <= window.innerHeight;
    placeAt(node, {
      left: Math.max(4, Math.min(event.clientX + 14, window.innerWidth - size.width - 8)),
      top: Math.max(4, isUnder ? event.clientY + 14 : event.clientY - size.height - 10),
    });
  };
  const hide = () => {
    if (!written) return;
    node.style.display = "none";
    written = null;
  };
  return { node, show, hide };
}
