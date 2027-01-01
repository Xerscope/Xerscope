// The controls of the Gantt's command bar: a list to pick from, the search of a row. Put before gantt.js in the
// same module.

// `choices`: [name, text] of each; `onPick(name)`
function picker(label, help, choices, value, onPick) {
  const field = element("label", "picker");
  field.title = help;
  const list = element("select");
  for (const [name, text] of choices) {
    const option = element("option", null, text);
    option.value = name;
    list.append(option);
  }
  list.value = value;
  list.addEventListener("change", () => onPick(list.value));
  field.append(element("span", null, label), list);
  return field;
}

// A list is drawn again after each choice, its counts and choices with it: the one used keeps the keyboard's focus
// (WCAG 2.2 SC 3.2.2)
function redrawList(bar, field) {
  const isUsed = bar.contains(bar.getRootNode().activeElement);
  bar.replaceChildren(field);
  if (isUsed) field.querySelector("select").focus();
}

const plainText = (text) => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

// [the field, how many rows it finds]; Enter goes to the next one, Shift+Enter to the one before: `goTo(row)`
function findBox(rows, goTo) {
  const find = element("input", "find");
  find.type = "search";
  find.placeholder = "Find a task";
  find.setAttribute("aria-label", "Find a Task ID, a name or a WBS node; Enter goes to the next one");
  const found = withAttributes(element("span", "label"), { role: "status" });
  const showFound = (text) => found.replaceChildren(element("span", null, text));
  const matchingRows = () => {
    const wanted = plainText(find.value.trim());
    return wanted ? rows.filter((row) => plainText(row.code + " " + row.name).includes(wanted)) : [];
  };
  let matchIndex = -1;
  find.addEventListener("input", () => {
    matchIndex = -1;
    const count = matchingRows().length;
    showFound(find.value.trim() ? count + " found" + (count ? ", Enter to go" : "") : "");
  });
  find.addEventListener("keydown", (event) => {
    const matches = matchingRows();
    if (event.key !== "Enter" || !matches.length) return;
    matchIndex = (matchIndex + (event.shiftKey ? matches.length - 1 : 1)) % matches.length;
    showFound(matchIndex + 1 + " of " + matches.length);
    goTo(matches[matchIndex]);
  });
  return [find, found];
}
