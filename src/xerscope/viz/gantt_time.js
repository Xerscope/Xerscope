// The Gantt's dates and time scales. Pure helpers, put before gantt.js in the same module (viz/gantt.py:
// gantt_assets).
const DAY_MS = 864e5;
const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// a date text of the data ("2026-10-07T17:00", viz/gantt.py: ISO_MINUTE) in ms, null without one
const timestampMs = (iso) => {
  if (!iso) return null;
  const [datePart, timePart] = iso.split("T");
  const [year, month, dayOfMonth] = datePart.split("-").map(Number);
  const [hour, minute] = (timePart || "00:00").split(":").map(Number);
  return Date.UTC(year, month - 1, dayOfMonth, hour, minute);
};
const dayText = (iso) => (iso ? iso.slice(0, 10) : "–");
// "7 Oct 26": short enough for a column of the grid
const shortDay = (iso) => {
  const [year, month, dayOfMonth] = iso.slice(0, 10).split("-").map(Number);
  return dayOfMonth + " " + MONTH_NAMES[month - 1] + " " + String(year).slice(2);
};
const signedText = (value, unit) => {
  if (value === null || value === undefined) return null;
  return (value > 0 ? "+" : "") + value + " " + unit;
};

// The one table of scales (viz/gantt.py: TIMESCALES names them): the density in px per day, none for
// the scale that fits the project in the width, and the two tiers of the header as units of UNITS. A
// scale is never looser than the room: a project shorter than the width is stretched to it (applyScale).
// At these densities a quarter, a month and a week are about 120, 120 and 84 px wide, room for a label.
const SCALES = {
  project: { pxPerDay: null, upper: "year", lower: "month" },
  quarter: { pxPerDay: 1.3, upper: "year", lower: "quarter" },
  month: { pxPerDay: 4, upper: "year", lower: "month" },
  week: { pxPerDay: 12, upper: "month-year", lower: "week" },
};
// the scale whose header suits a density that is none of the table's
const scaleNear = (density) => ["week", "month", "quarter"].find((name) => SCALES[name].pxPerDay <= density * 1.5) || "quarter";

// the month boundaries inside a span, as { timeMs, month }
const monthStarts = (startMs, endMs) => {
  const starts = [];
  const start = new Date(startMs);
  let year = start.getUTCFullYear();
  let month = start.getUTCMonth() + 1; // the first boundary inside the span
  for (;;) {
    if (month === 12) { month = 0; year++; }
    const timeMs = Date.UTC(year, month, 1);
    if (timeMs > endMs) return starts;
    starts.push({ timeMs, month });
    month++;
  }
};
const mondays = (startMs, endMs) => {
  const starts = [];
  const first = new Date(startMs);
  const daysToMonday = (8 - first.getUTCDay()) % 7 || 7;
  const firstMondayMs = Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), first.getUTCDate() + daysToMonday);
  for (let timeMs = firstMondayMs; timeMs <= endMs; timeMs += 7 * DAY_MS) starts.push({ timeMs });
  return starts;
};
// where each unit starts inside a span, and the label of a start (a Date)
const UNITS = {
  year: { starts: (...span) => monthStarts(...span).filter((start) => start.month === 0), text: (date) => String(date.getUTCFullYear()) },
  "month-year": { starts: monthStarts, text: (date) => MONTH_NAMES[date.getUTCMonth()] + " " + date.getUTCFullYear() },
  quarter: { starts: (...span) => monthStarts(...span).filter((start) => start.month % 3 === 0), text: (date) => "Q" + (Math.floor(date.getUTCMonth() / 3) + 1) },
  month: { starts: monthStarts, text: (date) => MONTH_NAMES[date.getUTCMonth()] },
  week: { starts: mondays, text: (date) => String(date.getUTCDate()).padStart(2, "0") },
};
const tierTicks = (unitName, startMs, endMs) => {
  const unit = UNITS[unitName];
  return unit.starts(startMs, endMs).map((start) => ({ timeMs: start.timeMs, label: unit.text(new Date(start.timeMs)) }));
};

const UPPER_GAP_PX = 70; // the least room a label of the upper tier needs before the next one
const LOWER_GAP_PX = 26;

// Two tiers, as in P6. The upper one also names the unit the span opens in, unless the next unit
// starts too soon for that label to be read (it would hide the next one's).
const ticksOf = (scaleName, startMs, endMs, pixelX) => {
  const { upper, lower } = SCALES[scaleName];
  const top = tierTicks(upper, startMs, endMs);
  if (!top.length || pixelX(top[0].timeMs) >= UPPER_GAP_PX) {
    top.unshift({ timeMs: startMs, label: UNITS[upper].text(new Date(startMs)) });
  }
  return { top, bottom: tierTicks(lower, startMs, endMs) };
};

// the ticks drawn, with their left edge: a label too close to the previous one is left out
const placedTicks = (ticks, className, leastGapPx, pixelX) => {
  const placed = [];
  let lastLeft = -Infinity;
  for (const tick of ticks) {
    const left = pixelX(tick.timeMs);
    if (left - lastLeft < leastGapPx) continue;
    const node = element("div", className);
    node.append(element("span", null, tick.label));
    node.style.left = left + "px";
    placed.push({ node, left });
    lastLeft = left;
  }
  return placed;
};

// The nodes of the header. An upper label stands for its whole unit: its tick is as wide as the unit, and
// the label stays at the grid's edge while the unit is in view (gantt.css), so that the year or month is
// read wherever the timeline is.
const scaleNodes = ({ top, bottom }, pixelX, widthPx) => {
  const units = placedTicks(top, "tick tier1", UPPER_GAP_PX, pixelX);
  units.forEach(({ node, left }, i) => {
    node.style.width = (i + 1 < units.length ? units[i + 1].left : widthPx) - left + "px";
  });
  return [...units, ...placedTicks(bottom, "tick tier2", LOWER_GAP_PX, pixelX)].map(({ node }) => node);
};
