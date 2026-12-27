// Puts the page together.

import { startActivity } from "./activity.js";
import { closeCard, openCard, updateCard } from "./agentcard.js";
import { api } from "./api.js";
import { startLab } from "./attacks.js";
import { BeatMaker } from "./beats.js";
import { choose, startCaseFile } from "./casefile.js";
import { byId } from "./dom.js";
import { Player } from "./player.js";
import { startQueue } from "./queue.js";
import { Scene } from "./scene.js";
import { nameWithSkill, on, plain, pollNow, store } from "./store.js";
import { showStopped, startTopbar } from "./topbar.js";
import { STATUS, checkText, choiceText } from "./words.js";

const HOLD = 4000; // Milliseconds that a suspension stays in the caption, so that people can read it.

const scene = new Scene(byId("scene"), {
  onAgent: (id) => {
    const agent = scene.agents.get(id);
    openCard(id, { x: agent.spot.x * scene.scale, y: agent.spot.y * scene.scale }, agent.element);
  },
  onSlip: choose,
});
const beatMaker = new BeatMaker(api.complaint);
const player = new Player(scene, { onBeat: describe, onIdle: settle });
let isCaughtUp = true; // True when every event the server will show has been read.
let holdUntil = 0;
let making = Promise.resolve(); // Keeps batches in order while details are fetched.

function caption(title, reason) {
  byId("caption-title").textContent = title;
  byId("caption-reason").textContent = reason;
}

// Says what the map is showing now.
function describe(beat) {
  const { kind, event, text } = beat;
  const name = scene.agents.get(beat.agentId)?.name;
  if (kind === "status") {
    caption(`${name} is ${STATUS[beat.status].toLowerCase()}`, plain(event.reason));
    holdUntil = beat.status === "suspended" ? performance.now() + HOLD : 0;
  } else if (kind === "back" && beat.slips.length > 1) {
    byId("caption-reason").textContent += `. ${beat.slips.length} complaints go back to the front desk to be done again.`;
  } else if (performance.now() < holdUntil) {
    return;
  } else if (kind === "choose") {
    caption(text, beat.receipt ? choiceText(beat.receipt, nameWithSkill(beat.receipt.skill)) : plain(event.reason));
  } else if (kind === "check" && !beat.isPassed) {
    caption(text, plain(checkText(name, event)));
  } else if (kind === "back" || kind === "flag" || event.kind === "needs_human") {
    caption(text ?? "", plain(event.reason));
  }
}

// When nothing is moving and nothing is hidden, the map must match the server exactly.
function settle() {
  const { state } = store;
  if (isCaughtUp && !state.running && !state.stopped && !player.isPlaying) scene.sync(state);
}

on("fresh", (state) => {
  closeCard();
  player.clear();
  beatMaker.forget();
  isCaughtUp = true;
  holdUntil = 0;
  scene.load(state);
  showStopped(state.stopped, player);
  caption("", state.counts.new ? "Press Process complaints to watch the agents work." : "");
});

on("update", (events, state, isUpToDate) => {
  scene.addNew(state);
  const round = player.round;
  making = making.then(async () => {
    const beats = events.length ? await beatMaker.make(events, state) : [];
    if (round !== player.round) return;
    isCaughtUp = isUpToDate;
    player.add(beats);
  });
  showStopped(state.stopped, player);
  updateCard();
});

function showView(name) {
  for (const each of ["live", "lab"]) {
    byId(each).hidden = each !== name;
    byId(`show-${each}`).setAttribute("aria-pressed", each === name);
  }
  scene.resize();
}

byId("show-live").addEventListener("click", () => showView("live"));
byId("show-lab").addEventListener("click", () => showView("lab"));

// The drawer and the page start below the top bar, so that STOP is never covered.
new ResizeObserver(([{ target }]) => {
  document.documentElement.style.setProperty("--top", `${target.offsetHeight}px`);
}).observe(document.querySelector(".topbar"));

startQueue(choose);
startCaseFile();
startActivity();
startLab();
startTopbar(player);
pollNow();
