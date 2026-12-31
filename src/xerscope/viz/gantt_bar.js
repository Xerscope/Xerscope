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

// [the field, how many rows it finds]; Enter goes to the next one, Shift+Enter to the one before: `goTo(row)`.
// `kept`: { text, matchId }, what was typed and the row reached, kept by the caller from one drawing to the next
function findBox(rows, kept, goTo) {
  const find = element("input", "find");
  find.type = "search";
  find.placeholder = "Find a task";
  find.setAttribute("aria-label", "Find a Task ID, a name or a WBS node; Enter goes to the next one");
  find.value = kept.text || "";
  const found = withAttributes(element("span", "label"), { role: "status" });
  const showFound = (text) => found.replaceChildren(element("span", null, text));
  const matchingRows = () => {
    const wanted = plainText(find.value.trim());
    return wanted ? rows.filter((row) => plainText(row.code + " " + row.name).includes(wanted)) : [];
  };
  // the place of the row reached among the matches, -1 when none is: a filter moves it or takes the row away
  const reachedIndex = (matches) => matches.findIndex((row) => row.id === kept.matchId);
  const showCount = () => {
    const matches = matchingRows();
    const index = reachedIndex(matches);
    if (!find.value.trim()) showFound("");
    else if (index >= 0) showFound(index + 1 + " of " + matches.length);
    else showFound(matches.length + " found" + (matches.length ? ", Enter to go" : ""));
  };
  showCount();
  find.addEventListener("input", () => {
    kept.text = find.value;
    delete kept.matchId;
    showCount();
  });
  find.addEventListener("keydown", (event) => {
    const matches = matchingRows();
    if (event.key !== "Enter" || !matches.length) return;
    const step = event.shiftKey ? matches.length - 1 : 1;
    // none reached: Enter starts at the first match, Shift+Enter at the last
    const reached = reachedIndex(matches);
    const from = reached >= 0 ? reached : event.shiftKey ? 0 : -1;
    const row = matches[(from + step) % matches.length];
    kept.matchId = row.id;
    showCount();
    goTo(row);
  });
  return [find, found];
}
