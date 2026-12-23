// What the Gantt and Trace Logic, two components of the same page, say to each other: "show this task". The
// task may not be drawn yet (a long press picks it first), so the request waits on the page until Trace Logic
// is drawn with it. Put before both scripts (viz/gantt.py: component_assets).
const TRACE_EVENT = "xerscope:trace";

function askTrace(code, isHistory) {
  Object.assign(document.documentElement.dataset, { traceAsked: code, traceHistory: isHistory ? "1" : "" });
  window.dispatchEvent(new Event(TRACE_EVENT));
}

// { isHistory } when the task `code` was asked for, once; null otherwise
function takeTraceAsked(code) {
  const { traceAsked, traceHistory } = document.documentElement.dataset;
  if (traceAsked !== code) return null;
  delete document.documentElement.dataset.traceAsked;
  delete document.documentElement.dataset.traceHistory;
  return { isHistory: traceHistory === "1" };
}
