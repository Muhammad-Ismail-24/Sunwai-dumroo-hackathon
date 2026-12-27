// The buttons at the top, and one line that says what is going on.

import { api } from "./api.js";
import { byId } from "./dom.js";
import { hold, on, refresh, startAgain, store } from "./store.js";
import { modeText } from "./words.js";

const QUIET = 4000; // Milliseconds without an event before the page says what it is waiting for
let lastNews = 0;
const buttons = { process: byId("process"), advance: byId("advance"), reset: byId("reset"), stop: byId("stop") };
const INTERRUPTED = "sunwai-interrupted"; // Remembered through a page reload.

let busy = null;

// The pale map and the red band, together with the real freeze.
export function showStopped(isStopped, player) {
  document.querySelector(".map").classList.toggle("stopped", isStopped);
  byId("stopped-band").hidden = !isStopped;
  if (isStopped && !player.scene.isFrozen) player.freeze();
  if (!isStopped && player.scene.isFrozen) player.thaw();
}

function showProblem(message) {
  byId("problem").textContent = message;
  byId("problem").hidden = !message;
}

// Every button says that it is working, and says plainly if it fails.
async function press(name, label, action) {
  if (busy) return;
  busy = name;
  showProblem("");
  buttons[name].setAttribute("aria-busy", "true");
  buttons[name].textContent = label;
  paint();
  try {
    await action();
  } catch (error) {
    showProblem(error.message);
  }
  busy = null;
  buttons[name].removeAttribute("aria-busy");
  paint();
}

function statusText({ counts, stopped, running, complaints, llm_mode }) {
  const total = complaints.length;
  const done = counts.awaiting_approval + counts.approved + counts.escalated;
  if (stopped) return `Stopped with ${done} of ${total} done`;
  const isQuiet = performance.now() - lastNews > QUIET;
  if (running && llm_mode !== "offline" && isQuiet) return `Waiting for Gemini: ${done} of ${total} done`;
  if (running) return `Agents are working: ${done} of ${total} done`;
  if (!total) return "There are no complaints";
  if (counts.approved === total) return `A person has closed all ${total}`;
  if (done === total) return `All ${total} are with a person now`;
  return `${total - done} ${total - done === 1 ? "complaint is" : "complaints are"} waiting`;
}

function paint() {
  const { state, isConnected } = store;
  if (!state) return;
  const canAct = isConnected && !busy;
  byId("mode").textContent = modeText(state);
  byId("run-status").textContent = isConnected ? statusText(state) : "Not connected";
  buttons.process.disabled = !canAct || state.running || state.stopped || !state.counts.new;
  buttons.advance.disabled = !canAct || state.running; // The clock must not jump in the middle of a run.
  buttons.reset.disabled = !canAct || state.running;
  buttons.stop.disabled = !canAct;
  buttons.stop.classList.toggle("resume", state.stopped);
  if (busy !== "process") buttons.process.textContent = "Process complaints";
  if (busy !== "advance") buttons.advance.textContent = "Advance 1 day";
  if (busy !== "reset") buttons.reset.textContent = "Reset";
  if (busy !== "stop") buttons.stop.textContent = state.stopped ? "Resume" : "STOP ALL AGENTS";
}

// The last run may still be letting go of its step, so ask a few times.
async function runAgain() {
  for (let attempt = 0; attempt < 10; attempt += 1) {
    try {
      return await api.run();
    } catch {
      await new Promise((done) => setTimeout(done, 150));
    }
  }
}

async function resume(player) {
  hold();
  try {
    await api.resume();
    if (sessionStorage.getItem(INTERRUPTED)) await runAgain();
    sessionStorage.removeItem(INTERRUPTED);
    showStopped(false, player);
  } finally {
    await refresh();
  }
}

async function stop(player) {
  if (store.state.running) sessionStorage.setItem(INTERRUPTED, "yes");
  hold();
  player.freeze(); // What people see freezes at once. The band waits until the server has really stopped.
  try {
    await api.stop();
    showStopped(true, player);
  } finally {
    await refresh(); // If it failed, this shows that the agents are still working.
  }
}

export function startTopbar(player) {
  buttons.process.addEventListener("click", () => press("process", "Starting", async () => {
    lastNews = performance.now();
    await api.run();
    await refresh();
  }));
  buttons.advance.addEventListener("click", () => press("advance", "Advancing", async () => {
    await api.advanceDay();
    await refresh();
  }));
  buttons.reset.addEventListener("click", () => press("reset", "Resetting", async () => {
    await api.reset();
    sessionStorage.removeItem(INTERRUPTED);
    await startAgain();
  }));
  buttons.stop.addEventListener("click", () => {
    if (store.state.stopped) press("stop", "Resuming", () => resume(player));
    else press("stop", "Stopping", () => stop(player));
  });
  on("fresh", paint);
  on("update", (events) => {
    if (events.length) lastNews = performance.now();
    paint();
  });
  on("connection", (isConnected) => {
    showProblem(isConnected ? "" : "The server cannot be reached. Check that it is still running. Trying again.");
    paint();
  });
}
