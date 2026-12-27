// Details of one agent, opened from the map.

import { api } from "./api.js";
import { refresh, store } from "./store.js";
import { PERMISSIONS, STATIONS, STATUS, whole } from "./words.js";

const card = document.getElementById("agent-card");
let openId = null;
let opener = null;
let cells = {}; // The values that can change while the card is open.
let shownStatus = "";

function add(parent, tag, text, className = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  parent.append(element);
  return element;
}

const reputationText = (agent) => Object.values(agent.reputation).map((score) => `${whole(score)} of 100`).join(", ");

function fill(agent) {
  card.replaceChildren();
  add(card, "h3", agent.name);
  const list = add(card, "dl", "");
  const rows = {
    Owner: agent.owner,
    Skill: agent.skills.map((skill) => STATIONS[skill].title).join(", "),
    "May": agent.permissions.map((permission) => PERMISSIONS[permission]).join(", "),
    Reputation: reputationText(agent),
    Status: STATUS[agent.status],
  };
  cells = {};
  for (const [name, value] of Object.entries(rows)) {
    add(list, "dt", name);
    cells[name] = add(list, "dd", value);
  }
  shownStatus = agent.status;
  const row = add(card, "div", "", "row");
  if (agent.status !== "suspended") addPauseButton(row, agent);
  add(row, "button", "Close", "button").addEventListener("click", closeCard);
}

function addPauseButton(row, agent) {
  const isPaused = agent.status === "paused";
  const button = add(row, "button", isPaused ? "Let it work again" : "Pause this agent", "button");
  button.addEventListener("click", async () => {
    button.disabled = true;
    button.textContent = isPaused ? "Unpausing" : "Pausing";
    try {
      await (isPaused ? api.unpauseAgent(agent.id) : api.pauseAgent(agent.id));
      await refresh(); // The new status redraws the card.
    } catch (error) {
      fill(agent);
      add(card, "p", error.message, "error");
    }
  });
}

const find = (id) => store.state.agents.find((agent) => agent.id === id);

export function openCard(id, spot, element) {
  openId = id;
  opener = element;
  fill(find(id));
  card.hidden = false;
  const room = card.parentElement.getBoundingClientRect();
  const left = Math.min(spot.x + 50, room.width - card.offsetWidth - 10);
  const top = Math.min(spot.y - 60, room.height - card.offsetHeight - 10);
  card.style.left = `${Math.max(10, left)}px`;
  card.style.top = `${Math.max(10, top)}px`;
  card.querySelector("button").focus();
}

// New numbers go in without touching the buttons, so the keyboard focus stays where it is.
export function updateCard() {
  if (!openId) return;
  const agent = find(openId);
  if (agent.status === shownStatus) cells.Reputation.textContent = reputationText(agent);
  else fill(agent);
}

export function closeCard() {
  if (card.hidden) return;
  card.hidden = true;
  openId = null;
  opener?.focus();
}

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeCard();
});
