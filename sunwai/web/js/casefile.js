// The case file: one complaint, its evidence, its score, its checks and its trust receipts.

import { api } from "./api.js";
import { byId, el } from "./dom.js";
import { showSelected } from "./queue.js";
import { makeReceipt } from "./receipt.js";
import { nameOf, on, plain, refresh, store } from "./store.js";
import { CATEGORIES, FACTORS, LEVELS, STATIONS, STEP_STATUS } from "./words.js";

const TABS = { score: "Score", action: "Action", checks: "Checks", receipt: "Trust receipts" };
const host = byId("case");
const parts = {
  head: el("div", { class: "case-head" }),
  tabs: el("div", { class: "tabs", role: "tablist", "aria-label": "Parts of the case file" }),
  decision: el("div", { class: "decision" }),
  body: el("div", { class: "scroll", id: "case-body", role: "tabpanel", tabindex: 0 }),
};
let openId = null;
let detail = null;
let isChosen = false; // True once a person picks a complaint. Until then the most serious one is shown.
let tab = "score";
let form = null; // The open Return form. Nothing redraws while it is there.

export function choose(id) {
  isChosen = true;
  if (id === openId) drawHead(); // Already open, so only the "Following" label changes.
  show(id);
}

function follow() {
  isChosen = false;
  form = null;
  followMostSerious();
  drawHead();
}

function followMostSerious() {
  const finished = store.state.complaints.filter((each) => ["awaiting_approval", "escalated"].includes(each.status));
  const top = finished.reduce((best, each) => ((each.score ?? -1) > (best?.score ?? -2) ? each : best), null);
  if (top && top.id !== openId) show(top.id);
  if (!top && !openId) drawNothing();
}

async function show(id) {
  if (id !== openId) {
    form = null;
    detail = null;
    parts.body.scrollTop = 0;
  }
  openId = id;
  showSelected(id);
  await load();
}

async function load() {
  const id = openId;
  try {
    const found = await api.complaint(id);
    if (id !== openId || JSON.stringify(found) === JSON.stringify(detail)) return;
    detail = found;
    draw();
  } catch (error) {
    if (id === openId && !detail) host.replaceChildren(el("p", { class: "empty error" }, error.message));
  }
}

function drawNothing() {
  const { counts } = store.state;
  const text = counts.approved && !counts.new ? "Everything is closed. Pick a complaint in the queue to read its file."
    : "No complaint is finished yet. The most serious one will open here, or pick any in the queue.";
  host.replaceChildren(el("div", { class: "panel-head" }, el("h2", { id: "case-title" }, "Case file")),
                       el("p", { class: "empty" }, text));
}

function draw() {
  if (!host.contains(parts.head)) {
    host.replaceChildren(parts.head, el("div", { class: "case-bar" }, parts.tabs, parts.decision), parts.body);
  }
  drawHead();
  if (form) return;
  host.classList.toggle("compact", tab !== "score");
  drawTabs();
  drawBody();
  drawDecision();
}

// The complaint in full, with the Reader's quote marked in it.
function markedText(text, evidence) {
  const start = evidence ? text.toLowerCase().indexOf(evidence.toLowerCase()) : -1;
  if (start < 0) return [text];
  const end = start + evidence.length;
  return [text.slice(0, start), el("mark", { title: "The Reader's evidence" }, text.slice(start, end)), text.slice(end)];
}

function drawHead() {
  if (!detail) return;
  const { complaint, facts } = detail;
  const days = complaint.waiting_days;
  const line = [el("h2", { id: "case-title", class: "sr-only" }, "Case file")];
  if (complaint.score !== null) {
    line.push(el("span", { class: "points" }, String(complaint.score)),
              el("span", { class: `level level-${complaint.level}` }, LEVELS[complaint.level]));
  }
  line.push(el("span", {}, `${CATEGORIES[complaint.category] ?? "Not read yet"}, ${days} ${days === 1 ? "day" : "days"} old`));
  if (complaint.needs_human) line.push(el("span", { class: "tag person" }, "Needs a person"));
  if (complaint.forgotten) line.push(el("span", { class: "tag forgotten" }, "Forgotten"));
  line.push(isChosen ? el("button", { type: "button", class: "link-button follow", onclick: follow }, "Follow the most serious")
    : el("span", { class: "follow" }, "Following the most serious so far"));
  parts.head.replaceChildren(el("div", { class: "case-line" }, ...line),
                             el("p", { class: "case-text" }, ...markedText(complaint.text, facts?.evidence)));
}

// Tabs

function openTab(name) {
  isChosen = true;
  tab = name;
  form = null;
  parts.body.scrollTop = 0;
  draw();
  parts.tabs.querySelector('[aria-selected="true"]').focus();
}

function drawTabs() {
  const names = Object.keys(TABS);
  if (!parts.tabs.children.length) {
    parts.tabs.append(...names.map((name) => el("button", {
      type: "button", role: "tab", "data-tab": name, "aria-controls": "case-body", onclick: () => openTab(name) }, TABS[name])));
    parts.tabs.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (step) openTab(names.at((names.indexOf(tab) + step) % names.length));
    });
  }
  for (const button of parts.tabs.children) {
    const isOpen = button.dataset.tab === tab;
    button.setAttribute("aria-selected", isOpen);
    button.tabIndex = isOpen ? 0 : -1;
  }
}

const drawers = { score: scoreTab, action: actionTab, checks: checksTab, receipt: receiptTab };

function drawBody() {
  parts.body.replaceChildren(el("div", { class: "tab-body" }, ...drawers[tab]()));
}

function scoreTab() {
  const { factors, complaint } = detail;
  if (complaint.score === null) return [el("p", { class: "hint" }, "There is no score yet.")];
  if (!factors.length) return [el("p", {}, "Nothing here adds points: no danger, no close deadline, few people and no long wait.")];
  const names = Object.keys(FACTORS);
  const full = Math.max(100, complaint.score);
  const shade = (factor) => `factor-${names.indexOf(factor.name)}`;
  const label = factors.map((each) => `${FACTORS[each.name]} ${each.points}`).join(", ");
  const room = parts.body.clientWidth - 28;
  const isWide = (each) => `${FACTORS[each.name]} ${each.points}`.length * 7.5 + 16 < (each.points / full) * room;
  const bar = el("div", { class: "score-bar", role: "img", "aria-label": `Score ${complaint.score}: ${label}` },
    ...factors.map((each) => el("div", { class: shade(each), style: `width: ${(each.points / full) * 100}%` },
                                isWide(each) ? `${FACTORS[each.name]} ${each.points}` : String(each.points))));
  const scale = el("div", { class: "scale", "aria-hidden": "true" }, ...[["Normal", 15], ["High", 30], ["Urgent", 50]]
    .map(([name, from]) => el("span", { style: `left: ${(from / full) * 100}%` }, room < 480 ? name : `${name} from ${from}`)));
  const rows = factors.flatMap((each) => [el("i", { class: shade(each) }), el("b", {}, `+${each.points}`),
                                          el("span", {}, `${FACTORS[each.name]}: ${each.reason}`)]);
  return [bar, scale, el("div", { class: "factors" }, ...rows),
          el("p", { class: "hint" }, "Fixed rules give these points. The department and the category give none.")];
}

function actionTab() {
  if (!detail.resolution) return [el("p", { class: "hint" }, "There is no suggested action yet.")];
  const { department, action } = detail.resolution;
  return [el("p", {}, el("b", {}, `Send to ${department}`)), el("p", {}, action),
          el("p", { class: "hint" }, "An agent drafted this. Nothing happens until a person approves it.")];
}

function checksTab() {
  if (!detail.steps.length) return [el("p", { class: "hint" }, "No agent has worked on this yet.")];
  return [el("ul", { class: "checks" }, ...detail.steps.map((step) => {
    const [word, look] = STEP_STATUS[step.status];
    const quote = step.skill === "read" && step.result?.evidence;
    return el("li", {}, el("span", { class: `verdict ${look}` }, word),
      el("span", {}, el("b", {}, STATIONS[step.skill].title), ` by ${nameOf(step.agent_id)}`),
      step.check ? el("p", {}, plain(step.check.reason)) : null,
      quote ? el("p", {}, `Quote used as evidence: "${step.result.evidence}"`) : null);
  }))];
}

function receiptTab() {
  if (!detail.receipts.length) return [el("p", { class: "hint" }, "Nobody has been chosen yet.")];
  return [el("div", { class: "receipts" }, ...detail.receipts.filter((each) => each.chosen_id).map(makeReceipt))];
}

// The decision

function drawDecision(message = "", isError = false) {
  const { status } = detail.complaint;
  const isStuck = status === "escalated";
  const text = message || {
    awaiting_approval: `For ${detail.complaint.department}`, new: "On the front desk", in_progress: "Agents are working on it", approved: "Closed by a person",
    escalated: "The agents could not finish it",
  }[status] || "";
  parts.decision.replaceChildren(el("p", { class: isError ? "error" : "", role: "status", title: text }, text));
  if (!isStuck && status !== "awaiting_approval") return;
  parts.decision.append(
    el("button", { type: "button", class: "button primary", onclick: approve }, isStuck ? "Close it" : "Approve"),
    el("button", { type: "button", class: "button", onclick: openForm }, isStuck ? "Try again" : "Return"));
}

async function decide(action, done) {
  isChosen = true;
  for (const button of parts.decision.querySelectorAll("button")) button.disabled = true;
  parts.decision.querySelector("p").textContent = "Saving";
  try {
    await action();
    form = null;
    await refresh();
    await load();
    draw();
    drawDecision(done);
  } catch (error) {
    if (!form) drawDecision(error.message, true);
    else {
      form.querySelector(".error").textContent = error.message;
      parts.decision.querySelector("p").textContent = "";
      for (const button of parts.decision.querySelectorAll("button")) button.disabled = false;
    }
  }
}

const approve = () => decide(() => api.approve(openId), "Closed by a person");

function openForm() {
  isChosen = true;
  drawHead();
  const isStuck = detail.complaint.status === "escalated";
  const done = detail.steps.filter((step) => step.status === "verified");
  const choice = (step) => el("label", {}, el("input", { type: "radio", name: "skill", value: step.skill, required: true }),
                              ` ${STATIONS[step.skill].title}, by ${nameOf(step.agent_id)}`);
  form = el("form", { id: "return-form", class: "tab-body return-form", onsubmit: sendBack },
    isStuck ? el("p", {}, "The agents start again from the beginning. No agent is blamed.")
      : el("fieldset", {}, el("legend", {}, "Which step was wrong?"), ...done.map(choice)),
    el("label", {}, el("b", {}, "Why?"), el("textarea", { name: "reason", rows: 2, maxlength: 500, required: true })),
    isStuck ? null : el("p", { class: "hint" }, "Only the agent that did this step loses reputation. The work is done again from there."),
    el("p", { class: "error", role: "alert" }));
  parts.body.replaceChildren(form);
  parts.decision.replaceChildren(el("p", { role: "status" }), el("button", { class: "button primary", form: "return-form" }, "Send back"),
    el("button", { type: "button", class: "button", onclick: () => { form = null; draw(); } }, "Cancel"));
  host.classList.add("compact");
  form.querySelector("input, textarea").focus();
}

function sendBack(event) {
  event.preventDefault();
  const data = new FormData(form);
  const reason = data.get("reason").trim();
  if (!reason) {
    form.querySelector(".error").textContent = "Please say why.";
    return;
  }
  decide(() => api.returnWork(openId, data.get("skill") ?? "read", reason),
         "Sent back. Press Process complaints");
}

export function startCaseFile() {
  on("fresh", () => {
    [openId, detail, form, isChosen] = [null, null, null, false];
    showSelected(null);
    drawNothing();
    followMostSerious();
  });
  on("update", (events) => {
    if (!isChosen) followMostSerious();
    if (openId && events.some((event) => event.complaint_id === openId)) load();
  });
}
