// Small drawing helpers: SVG elements, the paper slip, the stamp and the agent.

import { RING, SLIP } from "./layout.js";
import { CATEGORIES, LEVELS, STATUS, whole } from "./words.js";

const SVG = "http://www.w3.org/2000/svg";
export const LIMIT = 25; // Below this an agent is suspended.

export function svg(tag, attributes = {}, parent = null, text = null) {
  const element = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
  if (text !== null) element.textContent = text;
  parent?.append(element);
  return element;
}

export function moveTo(element, { x, y }, scale = 1) {
  element.style.transform = `translate(${x}px, ${y}px) scale(${scale})`;
}

export function addFlag(parent, x, y) {
  svg("path", { class: "flag", d: `M${x} ${y}h11l-3 4.5 3 4.5h-11z` }, parent);
}

export function addPaper(parent) {
  const { width, height } = SLIP;
  svg("rect", { class: "paper", x: -width / 2, y: -height / 2, width, height }, parent);
}

// The face of a slip shows what is known so far: first writing, then the category, then the score.
export function fillSlip(element, slip) {
  element.replaceChildren();
  element.setAttribute("class", `slip level-${slip.level || "none"}`);
  svg("path", { class: "paper", d: "M-41-29H30L41-18V29H-41Z" }, element);
  svg("path", { class: "fold", d: "M30-29V-18H41Z" }, element);
  svg("rect", { class: "edge", x: -41, y: -29, width: 7, height: 58 }, element);
  const lines = slip.category ? [[-17, 18], [-7, 30], [3, 12]] : [[-17, 18], [-7, 32], [3, 26], [13, 8]];
  if (slip.score === null) {
    for (const [y, end] of lines) svg("line", { class: "writing", x1: -27, y1: y, x2: end, y2: y }, element);
  } else {
    svg("text", { class: "points", x: -28, y: -7 }, element, slip.score);
    svg("text", { class: "word", x: -28, y: 8 }, element, LEVELS[slip.level]);
  }
  if (slip.category) svg("text", { class: "about", x: -28, y: 22 }, element, CATEGORIES[slip.category]);
  if (slip.needsHuman) addFlag(element, 22, -8);
}

export function addStamp(element, isPassed) {
  element.querySelector(".stamp")?.remove();
  const stamp = svg("g", { class: isPassed ? "stamp" : "stamp rejected" }, element);
  svg("rect", { x: -34, y: -10, width: 68, height: 20, rx: 2 }, stamp);
  svg("text", { x: 0, y: 4 }, stamp, isPassed ? "Checked" : "Rejected");
  stamp.style.transform = "translate(-2px, 37px) rotate(-6deg)";
  return stamp;
}

// One thin sheet in a pile on the human desk. Its edge shows the level.
export function addSheet(parent, slip, x, y) {
  const sheet = svg("g", { class: `sheet level-${slip.level || "none"}` }, parent);
  svg("rect", { class: "paper", x, y, width: 15, height: 25 }, sheet);
  svg("rect", { class: "edge", x, y, width: 4.5, height: 25 }, sheet);
  if (slip.needsHuman) addFlag(sheet, x + 3, y + 13);
  return sheet;
}

// The ring from 0 to 100, with the suspension line. The attack lab uses it too.
export function addRing(parent) {
  svg("circle", { class: "face", r: RING }, parent);
  svg("circle", { class: "track", r: RING }, parent);
  svg("circle", { class: "ring", r: RING, pathLength: 100, transform: "rotate(-90)" }, parent);
  svg("line", { class: "limit", x1: RING - 6, x2: RING + 6, y1: 0, y2: 0 }, parent); // 25 of 100 is at 3 o'clock.
  svg("text", { class: "score", y: 7 }, parent);
  svg("rect", { class: "bar", x: -43, y: 12, width: 86, height: 21 }, parent);
  svg("text", { class: "bar-word", y: 27 }, parent);
}

export function addAgent(parent, agent, spot) {
  const element = svg("g", { class: "agent", tabindex: 0, role: "button" }, parent);
  moveTo(element, spot);
  svg("circle", { class: "halo", r: RING + 7 }, element);
  addRing(element);
  svg("text", { class: "name", y: 50 }, element, agent.name);
  svg("text", { class: "owner", y: 65 }, element, agent.owner);
  return element;
}

export function paintAgent(element, agent, isHolding = false) {
  const classes = ["agent", agent.status];
  if (isHolding) classes.push("holding");
  if (agent.score < LIMIT) classes.push("low");
  element.setAttribute("class", classes.join(" "));
  element.querySelector(".ring").style.strokeDasharray = `${agent.score} 100`;
  element.querySelector(".score").textContent = whole(agent.score);
  element.querySelector(".bar-word").textContent = STATUS[agent.status];
  element.setAttribute("aria-label",
    `${agent.name}, owned by ${agent.owner}, reputation ${whole(agent.score)}, ${STATUS[agent.status]}`);
}
