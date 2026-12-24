// A part of the page drawn over all of it: the chart in full screen, Trace Logic. It is a modal dialog of the
// browser, not a z-index: a z-index holds within the box Streamlit draws the component in only, so that the
// page's own widgets came over the chart and took its clicks. The dialog is above everything, keeps the
// keyboard out of the page underneath, and Esc reaches the one on top alone.

// moves a part without losing the keyboard's place in it
function moveKeepingFocus(part, move) {
  const focused = part.getRootNode().activeElement;
  move();
  if (focused && part.contains(focused)) focused.focus({ preventScroll: true });
}

function coverPage(dialog, part) {
  if (part.parentElement === dialog) return;
  moveKeepingFocus(part, () => {
    dialog.append(part);
    dialog.showModal();
  });
}

// the part goes back to its place in the page, right before its dialog
function uncoverPage(dialog, part) {
  if (part.parentElement !== dialog) return;
  moveKeepingFocus(part, () => {
    dialog.close();
    dialog.before(part);
  });
}
