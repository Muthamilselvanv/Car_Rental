export function categoryPicker(select) {
  const field = select.closest(".category-field");
  const trigger = field.querySelector("button");
  const list = field.querySelector('[role="listbox"]');
  const value = trigger.querySelector("#category-value");
  const options = Array.from(select.options, (option, index) => {
    const item = document.createElement("li");
    item.role = "option";
    item.tabIndex = -1;
    item.textContent = option.textContent;
    const check = document.createElement("span");
    check.className = "category-check";
    check.setAttribute("aria-hidden", "true");
    check.textContent = "✓";
    item.append(check);
    item.addEventListener("click", () => choose(index));
    list.append(item);
    return item;
  });

  function sync() {
    const selected = Math.max(0, select.selectedIndex);
    value.textContent = select.options[selected].textContent;
    options.forEach((option, index) => option.setAttribute("aria-selected", index === selected));
  }

  function close(restoreFocus = false) {
    list.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) trigger.focus();
  }

  function open(index = Math.max(0, select.selectedIndex)) {
    list.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
    options[index].focus();
  }

  function choose(index) {
    select.selectedIndex = index;
    sync();
    close(true);
  }

  trigger.addEventListener("click", () => list.hidden ? open() : close());
  trigger.addEventListener("keydown", event => {
    if (!["ArrowDown", "ArrowUp"].includes(event.key)) return;
    event.preventDefault();
    open(event.key === "ArrowUp" && select.selectedIndex === 0 ? options.length - 1 : select.selectedIndex);
  });
  list.addEventListener("keydown", event => {
    const index = options.indexOf(document.activeElement);
    const moves = {ArrowDown: Math.min(index + 1, options.length - 1), ArrowUp: Math.max(index - 1, 0), Home: 0, End: options.length - 1};
    if (event.key in moves) {
      event.preventDefault();
      options[moves[event.key]].focus();
    } else if (["Enter", " "].includes(event.key)) {
      event.preventDefault();
      choose(index);
    } else if (event.key === "Escape") {
      event.preventDefault();
      close(true);
    } else if (event.key === "Tab") {
      trigger.focus();
      close();
    } else if (event.key.length === 1) {
      const reordered = [...options.slice(index + 1), ...options.slice(0, index + 1)];
      const match = reordered.find(option => option.textContent.toLowerCase().startsWith(event.key.toLowerCase()));
      if (match) match.focus();
    }
  });
  document.addEventListener("pointerdown", event => {
    if (!field.contains(event.target)) close();
  });
  field.addEventListener("focusout", event => {
    if (!field.contains(event.relatedTarget)) close();
  });
  select.addEventListener("change", sync);
  sync();
  field.querySelector("label").htmlFor = trigger.id;
  select.hidden = true;
  trigger.hidden = false;
}
