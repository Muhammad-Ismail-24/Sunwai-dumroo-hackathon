// The one shared copy of what the server says. Everything on the page listens to it.

import { api } from "./api.js";
import { tidy } from "./words.js";

const FAST = 500; // Milliseconds between polls while agents work
const SLOW = 1500; // and while nothing happens

const listeners = { fresh: [], update: [], connection: [] };
let cursor = 0; // The last event we have seen
let timer = 0;
let current = null; // The poll in progress, so that two never overlap
let isFirst = true;
let isHeld = false;
let round = 0; // Goes up at STOP and Resume, so that an answer from before is thrown away.

export const store = { state: null, isConnected: true };

export function nameOf(agentId) {
  return store.state?.agents.find((agent) => agent.id === agentId)?.name ?? agentId;
}

// Agents of other stations were never going to do this step, so a sentence about it leaves them out.
export function nameWithSkill(skill) {
  return (agentId) => store.state.agents.find((agent) => agent.id === agentId && agent.skills.includes(skill))?.name;
}

// The server's own words, with names in place of ids and whole numbers.
export function plain(reason) {
  return tidy(reason).replace(/[\w-]+/g, nameOf);
}

// "fresh": start again from this state. "update": new events and a newer state. "connection": lost or back.
export function on(topic, listener) {
  listeners[topic].push(listener);
}

function tell(topic, ...values) {
  for (const listener of listeners[topic]) listener(...values);
}

function setConnected(isConnected) {
  if (store.isConnected === isConnected) return;
  store.isConnected = isConnected;
  tell("connection", isConnected);
}

async function poll() {
  if (isHeld) return;
  const mine = round;
  const state = await api.state();
  if (mine !== round) return;
  store.state = state;
  // Event ids start again after a reset, so a smaller last id means that everything is new.
  if (isFirst || state.last_event_id < cursor) {
    isFirst = false;
    cursor = state.last_event_id;
    tell("fresh", state);
    return;
  }
  const events = state.last_event_id > cursor ? await api.events(cursor) : [];
  if (mine !== round) return;
  if (events.length) cursor = events.at(-1).id;
  tell("update", events, state, state.last_event_id === cursor);
}

function schedule() {
  clearTimeout(timer);
  timer = setTimeout(pollNow, store.state?.running ? FAST : SLOW);
}

export function pollNow() {
  current ??= poll()
    .then(() => setConnected(true))
    .catch((error) => {
      setConnected(false);
      console.warn(error.message);
    })
    .finally(() => {
      current = null;
      schedule();
    });
  return current;
}

// While STOP or Resume is on its way, nothing older may change the page.
export function hold() {
  isHeld = true;
  round += 1;
}

// After a button: wait for any poll already on its way, then ask again.
export async function refresh() {
  isHeld = false;
  if (current) await current;
  await pollNow();
}

// After a reset: forget the cursor and draw everything again.
export async function startAgain() {
  if (current) await current;
  isFirst = true;
  await pollNow();
}
