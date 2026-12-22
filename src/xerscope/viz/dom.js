// What the components of the page share (viz/gantt.py: component_assets puts it before their scripts).

const SVG_NAMESPACE = "http://www.w3.org/2000/svg";

// The one place that writes text in the page: schedule text comes from the XER file, it is only ever
// written with textContent, never parsed as HTML.
function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function withAttributes(node, attributes) {
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  return node;
}

function svgElement(tag, className, attributes) {
  const node = document.createElementNS(SVG_NAMESPACE, tag);
  if (className) node.setAttribute("class", className);
  return withAttributes(node, attributes || {});
}

// One listener per page and per name, whatever the number of times the component is drawn again: the
// one of the drawing before is kept on the host element and taken off first.
function listenOnce(host, name, type, listener) {
  if (host[name]) window.removeEventListener(type, host[name]);
  host[name] = listener;
  window.addEventListener(type, listener);
}
