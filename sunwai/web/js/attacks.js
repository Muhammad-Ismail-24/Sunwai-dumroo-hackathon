// The attack lab: run a real attack, replay its report step by step, then show what was stopped and what was not.

import { api } from "./api.js";
import { byId, el } from "./dom.js";
import { Stage, ringPair } from "./stage.js";
import { plain } from "./store.js";
import { whole } from "./words.js";

const ATTACKS = {
  impersonation: {
    title: "Impersonation", attacker: "ShadowDesk", token: "Message", victim: { name: "RouteRight", role: "The one it copies" },
    about: "ShadowDesk pretends to be RouteRight, to act in its name or ruin its reputation.",
  },
  fake_reviews: {
    title: "Fake reviews", attacker: "StarBoost", token: "Review", victim: { name: "HelpDesk", role: "Its honest rival" },
    about: "StarBoost and five accounts of the same owner give each other praise they did not earn.",
  },
  bad_work: {
    title: "Bad work", attacker: "SpeedySolve", token: "Work", victim: null,
    about: "SpeedySolve reads properly until it is trusted, then stops reading and marks everything as harmless.",
    measured: "Measured earlier, not live: in 20 other runs it was caught before any real complaint 12 times, and "
      + "after 1 or 2 wrong ones 8 times. It was never missed, but 20 runs do not prove it can never escape.",
  },
};
const host = byId("replay");
const panels = new Map();
let stage = null;

function addPanel(name, info) {
  const button = el("button", { type: "button", class: "button primary", onclick: () => run(name) }, "Run");
  const outcome = el("p", { class: "outcome", role: "status" });
  const element = el("article", { class: "attack" }, el("h3", {}, info.title), button, el("p", {}, info.about), outcome);
  byId("attack-panels").append(element);
  panels.set(name, { element, button, outcome });
}

async function run(name) {
  stage?.skip();
  const { button, outcome } = panels.get(name);
  for (const each of panels.values()) each.button.disabled = true;
  button.textContent = "Running";
  outcome.className = "outcome";
  outcome.textContent = "The attack is running on the real network code";
  try {
    const report = await api.attack(name);
    outcome.textContent = outcomeText(report);
    replay(name, report);
  } catch (error) {
    outcome.className = "outcome error";
    outcome.textContent = error.message;
  }
  for (const each of panels.values()) each.button.disabled = false;
  button.textContent = "Run again";
}

function outcomeText({ steps, got_through: through }) {
  const wrong = through.filter((line) => line.startsWith('"')).length;
  if (wrong) return `${wrong} wrong ${wrong === 1 ? "reading" : "readings"} got through`;
  return through.length ? "Something got through" : `${steps.length} of ${steps.length} tries blocked`;
}

function item(title, text = "") {
  return el("li", {}, title, text ? el("span", {}, text) : null);
}

function makeResults() {
  const blocked = el("ul");
  const through = el("ul");
  return { blocked, through, element: el("div", { class: "results" },
    el("div", {}, el("h4", {}, "What was stopped"), blocked), el("div", {}, el("h4", {}, "What got through"), through)) };
}

function reputations(info, report) {
  const { reputation_before: before, reputation_after: after } = report;
  const parts = [ringPair(info.attacker, before, after),
                 el("p", {}, `${whole(before)} before, ${whole(after)} after${after < 25 ? ". Suspended" : ""}`)];
  if (info.victim) {
    const [first, last] = [report.victim_reputation_before, report.victim_reputation_after];
    parts.push(ringPair(info.victim.name, first, last),
               el("p", {}, first === last ? `${whole(first)} before and after. Not harmed` : `${whole(first)} before, ${whole(last)} after`));
  }
  if (info.measured) parts.push(el("p", {}, info.measured));
  return parts;
}

async function replay(name, report) {
  const info = ATTACKS[name];
  stage?.skip();
  for (const [each, { element }] of panels) element.classList.toggle("shown", each === name);
  const place = el("div", { class: "stage" });
  const side = el("div", { class: "reputations" });
  const words = el("div", { class: "try", role: "status" });
  const results = makeResults();
  const summary = el("p", { class: "summary", hidden: true }, plain(report.summary));
  const again = el("button", { type: "button", class: "button", onclick: () => replay(name, report) }, "Replay");
  const skip = el("button", { type: "button", class: "button", onclick: () => mine.skip() }, "Skip to the result");
  host.replaceChildren(
    el("div", { class: "replay-head" }, el("h3", {}, `${info.title}: replay of the run that just finished`), again, skip),
    el("div", { class: "replay-body" }, place, side), words, results.element, summary);
  if (host.getBoundingClientRect().top > innerHeight - 300) host.scrollIntoView();
  const mine = new Stage(place, report, info);
  stage = mine;
  side.replaceChildren(el("p", {}, "Reputation before and after appears when the replay ends."),
                       info.measured ? el("p", {}, info.measured) : "");
  await mine.play((index) => showStep(report, index, words, results));
  if (stage !== mine) return;
  words.replaceChildren(el("b", {}, "The replay has ended"), outcomeText(report));
  if (!report.got_through.length) results.through.replaceChildren(item("Nothing got through in this run"));
  side.replaceChildren(...reputations(info, report));
  summary.hidden = false;
  skip.disabled = true;
}

// Each step adds its line. The list of what got through comes straight from the report.
function showStep(report, index, words, results) {
  const step = report.steps[index];
  const verdict = step.blocked ? "Stopped" : "Got through";
  words.replaceChildren(el("b", {}, `${index + 1} of ${report.steps.length}: ${step.tried}`), `${verdict}. ${plain(step.response)}`);
  if (step.blocked) {
    results.blocked.append(item(step.tried, plain(step.response)));
    return;
  }
  const open = report.steps.slice(0, index + 1).filter((each) => !each.blocked).length;
  const isLast = report.steps.slice(index + 1).every((each) => each.blocked);
  results.through.replaceChildren(...report.got_through.slice(0, isLast ? undefined : open).map((line) => item(line)));
}

export function startLab() {
  for (const [name, info] of Object.entries(ATTACKS)) addPanel(name, info);
  host.append(el("p", { class: "empty" }, "Run an attack to watch it here. Each one really attacks the same network code, "
    + "in its own temporary copy, so the live complaints are never touched."));
}
