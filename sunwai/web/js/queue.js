// The queue: most serious first. Rows slide to their new place when a score arrives.

import { api } from "./api.js";
import { byId, el } from "./dom.js";
import { on, refresh, store } from "./store.js";
import { CATEGORIES, LEVELS } from "./words.js";

const list = byId("rows");
const rows = new Map(); // complaint id -> { element, parts, place }
let filter = "all";
let shown = []; // Ids in the order on screen
let selectedId = null;
let onChoose = () => {};

// Closed ones last, then by score. Those without a score wait below, oldest first.
function inOrder(complaints) {
  const key = (each) => [each.status === "approved" ? 1 : 0, -(each.score ?? -1), -each.waiting_days];
  return complaints.map((each) => [key(each), each])
    .sort(([a], [b]) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]).map(([, each]) => each);
}

function makeRow(id) {
  const parts = {};
  for (const name of ["points", "level", "text", "flags", "about", "days"]) parts[name] = el("span", { class: name });
  const element = el("li", { role: "option", tabindex: -1, onclick: () => choose(id) }, ...Object.values(parts));
  list.append(element);
  return { element, parts, place: null };
}

function fillRow({ element, parts }, complaint) {
  const { score, level, status, waiting_days: days } = complaint;
  const isClosed = status === "approved";
  parts.points.textContent = score ?? "";
  parts.level.textContent = score === null ? (status === "in_progress" ? "Working" : "Waiting") : LEVELS[level];
  parts.level.className = `level level-${level || "none"}`;
  parts.text.textContent = complaint.text;
  parts.text.classList.toggle("closed", isClosed);
  parts.about.textContent = CATEGORIES[complaint.category] ?? "Not read yet";
  parts.days.textContent = `${days} ${days === 1 ? "day" : "days"}`;
  const flags = [];
  if (isClosed) flags.push(el("span", { class: "tag" }, "Closed"));
  if (complaint.needs_human) flags.push(el("span", { class: "tag person" }, "Needs a person"));
  if (complaint.forgotten) flags.push(el("span", { class: "tag forgotten" }, "Forgotten"));
  parts.flags.replaceChildren(...flags);
}

function place(row, index, height) {
  if (row.place === index && row.height === height) return;
  if (row.place !== null && index < row.place) {
    row.element.classList.add("rising");
    setTimeout(() => row.element.classList.remove("rising"), 600);
  }
  row.place = index;
  row.height = height;
  row.element.style.transform = `translateY(${index * height}px)`;
}

function draw() {
  const { complaints } = store.state;
  const visible = inOrder(complaints).filter((each) => filter === "all" || each.category === filter);
  shown = visible.map((each) => each.id);
  const height = parseFloat(getComputedStyle(list).getPropertyValue("--row"));
  for (const complaint of complaints) {
    if (!rows.has(complaint.id)) rows.set(complaint.id, makeRow(complaint.id));
    const row = rows.get(complaint.id);
    const index = shown.indexOf(complaint.id);
    row.element.hidden = index < 0;
    if (index < 0) {
      row.place = null;
      continue;
    }
    fillRow(row, complaint);
    place(row, index, height);
    row.element.setAttribute("aria-posinset", index + 1);
    row.element.setAttribute("aria-setsize", shown.length);
  }
  list.style.height = `${shown.length * height}px`;
  byId("queue-empty").hidden = shown.length > 0;
  byId("queue-empty").textContent = complaints.length ? "No complaint in this category yet." : "The queue is empty.";
  mark();
}

function mark() {
  const first = shown.includes(selectedId) ? selectedId : shown[0];
  for (const [id, { element }] of rows) {
    element.setAttribute("aria-selected", id === selectedId);
    element.tabIndex = id === first ? 0 : -1;
  }
}

function choose(id) {
  onChoose(id);
  rows.get(id)?.element.focus({ preventScroll: true });
}

// Called by the case file, so that both always show the same complaint.
export function showSelected(id) {
  selectedId = id;
  if (store.state) mark();
}

// The filter: only categories that a Reader has really found

const filterButtons = new Map(["all", ...Object.keys(CATEGORIES)].map((category) => [category,
  el("button", { type: "button", onclick: () => { filter = category; drawFilters(); draw(); } })]));
byId("filters").append(...filterButtons.values());

function drawFilters() {
  const { complaints } = store.state;
  for (const [category, button] of filterButtons) {
    const count = category === "all" ? complaints.length : complaints.filter((each) => each.category === category).length;
    button.textContent = `${CATEGORIES[category] ?? "All"} ${count}`;
    button.hidden = !count && category !== filter && category !== "all";
    button.setAttribute("aria-pressed", category === filter);
  }
}

// Adding a complaint

const form = byId("add-form");
const text = byId("add-text");

function showForm(isOpen) {
  form.hidden = !isOpen;
  byId("add-open").setAttribute("aria-expanded", isOpen);
  byId("add-note").className = "hint";
  byId("add-note").textContent = store.state?.llm_mode === "offline"
    ? "Without the internet, a new text is read by simple keywords, not by Gemini."
    : "Gemini reads a new text. If it is busy, this can take a few minutes.";
  (isOpen ? text : byId("add-open")).focus();
}

async function add(event) {
  event.preventDefault();
  const button = form.querySelector(".primary");
  button.disabled = true;
  button.textContent = "Adding";
  try {
    const { id } = await api.addComplaint(text.value);
    text.value = "";
    filter = "all";
    await refresh();
    showForm(false);
    choose(id);
    rows.get(id)?.element.scrollIntoView({ block: "nearest" });
  } catch (error) {
    byId("add-note").className = "error";
    byId("add-note").textContent = error.message;
  }
  button.disabled = false;
  button.textContent = "Add to the front desk";
}

function onKey(event) {
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  const now = shown.findIndex((id) => rows.get(id).element === document.activeElement);
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    if (now >= 0) choose(shown[now]);
  } else if (step || event.key === "Home" || event.key === "End") {
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? shown.length - 1 : now + step;
    if (!shown[next]) return;
    choose(shown[next]);
    rows.get(shown[next]).element.scrollIntoView({ block: "nearest" });
  }
}

export function startQueue(chooseComplaint) {
  onChoose = chooseComplaint;
  list.addEventListener("keydown", onKey);
  form.addEventListener("submit", add);
  byId("add-open").addEventListener("click", () => showForm(form.hidden));
  byId("add-cancel").addEventListener("click", () => showForm(false));
  matchMedia("(max-width: 700px)").addEventListener("change", () => store.state && draw());
  on("fresh", () => {
    for (const { element } of rows.values()) element.remove();
    rows.clear();
    drawFilters();
    draw();
  });
  on("update", () => {
    drawFilters();
    draw();
  });
}
