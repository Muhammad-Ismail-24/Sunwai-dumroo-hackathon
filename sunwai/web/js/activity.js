// The activity drawer: every event in plain words. It is also the text version of the map.

import { api } from "./api.js";
import { byId, el } from "./dom.js";
import { nameOf, on, plain, store } from "./store.js";
import { EVENTS } from "./words.js";

const MOST = 400; // Rows on screen. Older ones are still in the database.
const drawer = byId("activity");
const opener = byId("show-activity");
const events = new Map(); // id -> event
let hasHistory = false;

const count = el("p", { class: "hint" });
const list = el("ol", { tabindex: 0, "aria-label": "Events, newest first" });
const picker = el("select", { onchange: draw });
drawer.append(
  el("div", { class: "activity-head" }, el("h2", { id: "activity-title" }, "Activity"),
     el("button", { type: "button", class: "button", onclick: () => show(false) }, "Close"),
     el("label", {}, "Show", picker), count),
  list);

function row(event) {
  const [title, look] = EVENTS[event.kind] ?? ["Event", ""];
  const who = event.agent_id ? nameOf(event.agent_id) : "";
  return el("li", { class: look, "data-id": event.id }, el("b", {}, who ? `${title}, ${who}` : title), plain(event.reason));
}

const isWanted = (event) => picker.value === "" || event.agent_id === picker.value;

function draw() {
  const wanted = [...events.values()].filter(isWanted).sort((a, b) => b.id - a.id);
  list.replaceChildren(...wanted.slice(0, MOST).map(row));
  showCount(wanted.length);
}

function showCount(total) {
  count.textContent = total > MOST ? `The newest ${MOST} of ${total} events` : `${total} ${total === 1 ? "event" : "events"}`;
}

// New rows go on top. The browser keeps the reader's place in the list.
function addRows(fresh) {
  const wanted = fresh.filter((event) => !events.has(event.id)).filter(isWanted);
  for (const event of fresh) events.set(event.id, event);
  if (drawer.hidden || !wanted.length) return;
  list.prepend(...wanted.sort((a, b) => b.id - a.id).map(row));
  while (list.children.length > MOST) list.lastChild.remove();
  showCount([...events.values()].filter(isWanted).length);
}

function fillPicker() {
  const before = picker.value;
  picker.replaceChildren(el("option", { value: "" }, "All agents"),
    ...store.state.agents.map((agent) => el("option", { value: agent.id }, agent.name)));
  picker.value = before;
}

async function show(isOpen) {
  drawer.hidden = !isOpen;
  opener.setAttribute("aria-expanded", isOpen);
  if (!isOpen) {
    opener.focus();
    return;
  }
  picker.focus();
  if (!hasHistory) {
    count.textContent = "Loading";
    try {
      for (const event of await api.events(0)) events.set(event.id, event);
      hasHistory = true;
    } catch (error) {
      count.textContent = error.message;
      return;
    }
  }
  draw();
}

export function startActivity() {
  opener.addEventListener("click", () => show(drawer.hidden));
  drawer.addEventListener("keydown", (event) => {
    if (event.key === "Escape") show(false);
  });
  on("fresh", () => {
    events.clear();
    hasHistory = false;
    fillPicker();
    if (!drawer.hidden) show(true);
  });
  on("update", addRows);
}
