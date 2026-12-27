// The small map in the attack lab. It replays a real AttackReport and never adds a step of its own.

import { LIMIT, addAgent, moveTo, paintAgent, svg } from "./draw.js";
import { el } from "./dom.js";
import { signed, whole } from "./words.js";

const calm = matchMedia("(prefers-reduced-motion: reduce)");
const TRAVEL = 650;
const DEEP = 600; // The gate runs past the bottom, so it reaches the edge however tall the stage is.
const EASE = "cubic-bezier(0.45, 0, 0.25, 1)";

export class Stage {
  constructor(host, report, info) {
    Object.assign(this, { host, report, info, isSkipping: false });
    const width = host.clientWidth || 700;
    const isNarrow = width < 560;
    const height = isNarrow ? 252 : 216;
    const low = isNarrow ? 205 : 160;
    const edge = isNarrow ? 0.24 : 0.16;
    const gate = Math.round(width * 0.37);
    const inside = width - gate;
    this.spots = {
      rogue: { x: Math.round(gate * 0.45), y: 92 },
      gate: { x: gate - 48, y: isNarrow ? 176 : 92 }, // On a phone, below the attacker and its name.
      victim: { x: gate + inside * 0.5, y: 92 },
      desk: { x: gate + inside * edge, y: low },
      worker: { x: gate + inside * 0.48, y: 92 },
      human: { x: gate + inside * (1 - edge), y: low },
    };
    this.root = svg("svg", { viewBox: `0 0 ${width} ${height}`, preserveAspectRatio: "xMidYMin meet", width: "100%", class: "scene", role: "img",
                             "aria-label": "Replay of the attack. The text below says the same." });
    svg("rect", { class: "inside", x: gate, y: 0, width: inside, height: DEEP }, this.root);
    svg("line", { class: "gate", x1: gate, x2: gate, y1: 0, y2: DEEP }, this.root);
    svg("text", { class: "place", x: 12, y: 22 }, this.root, "Outside");
    svg("text", { class: "place", x: gate + 12, y: 22 }, this.root, isNarrow ? "Inside the network" : "Inside the trust network");
    this.actors = svg("g", {}, this.root);
    this.tokens = svg("g", {}, this.root);
    host.replaceChildren(this.root);
    this.rogue = this.addActor(info.attacker, "QuickFix Services", report.reputation_before, this.spots.rogue);
    if (info.victim) this.addActor(info.victim.name, info.victim.role, report.victim_reputation_before, this.spots.victim);
  }

  addActor(name, owner, score, spot) {
    const agent = { name, owner, score, status: "active", spot };
    agent.element = addAgent(this.actors, agent, spot);
    agent.element.removeAttribute("tabindex");
    agent.element.setAttribute("role", "img");
    paintAgent(agent.element, agent);
    return agent;
  }

  skip() {
    this.isSkipping = true;
    for (const animation of this.root.getAnimations({ subtree: true })) animation.finish();
  }

  animate(element, frames, duration) {
    if (this.isSkipping || document.hidden || !this.host.clientWidth) return Promise.resolve();
    return element.animate(frames, { duration, easing: EASE }).finished.catch(() => {});
  }

  wait(duration) {
    return this.animate(this.root, [], duration);
  }

  async move(element, from, to) {
    moveTo(element, to);
    const at = ({ x, y }) => ({ transform: `translate(${x}px, ${y}px)` });
    await this.animate(element, calm.matches ? [{ opacity: 0 }, { opacity: 1 }] : [at(from), at(to)], TRAVEL);
  }

  addToken(text) {
    const token = svg("g", { class: "token" }, this.tokens);
    const width = Math.max(66, text.length * 7.2 + 16);
    svg("rect", { class: "paper", x: -width / 2, y: -15, width, height: 30 }, token);
    svg("text", { y: 5 }, token, text);
    return token;
  }

  stamp(spot, isBlocked) {
    const stamp = svg("g", { class: isBlocked ? "verdict-stamp" : "verdict-stamp in" }, this.tokens);
    svg("rect", { x: -44, y: -13, width: 88, height: 26, rx: 2 }, stamp);
    svg("text", { y: 5 }, stamp, isBlocked ? "Blocked" : "Got through");
    moveTo(stamp, { x: spot.x, y: spot.y + 40 });
    return this.animate(stamp, [{ opacity: 0 }, { opacity: 1 }], 160);
  }

  setScore(agent, score, isSuspended) {
    const change = score - agent.score;
    agent.score = score;
    if (isSuspended) agent.status = "suspended";
    paintAgent(agent.element, agent);
    if (!change || this.isSkipping) return;
    const rise = svg("g", { class: `rise ${change < 0 ? "down" : "up"}` }, this.tokens);
    svg("text", { x: agent.spot.x + 43, y: agent.spot.y - 18 }, rise, signed(change));
    this.animate(rise, [{ opacity: 1 }, { opacity: 1, offset: 0.8 }, { opacity: 0 }], 1800).then(() => rise.remove());
  }

  clearTokens() {
    this.tokens.replaceChildren();
  }

  // One try: a message leaves the account that sent it, and the gate stops it or lets it in.
  async tryGate(step) {
    const actor = /^([A-Z][a-z]+[A-Z]\w+)\b/.exec(step.tried)?.[1] ?? this.info.attacker;
    const { rogue, gate, victim } = this.spots;
    const token = this.addToken(actor === this.info.attacker ? this.info.token : `${actor}'s ${this.info.token.toLowerCase()}`);
    const end = step.blocked ? gate : victim;
    await this.move(token, { x: rogue.x, y: rogue.y }, { x: end.x, y: end.y });
    await this.stamp(end, step.blocked);
  }

  async endGate() {
    const { reputation_after: after } = this.report;
    this.clearTokens();
    this.setScore(this.rogue, after, after < LIMIT);
    await this.wait(900);
  }

  // Bad work has its own five steps, in the order of the report.

  async lazyNewcomer(step) {
    const spot = { x: this.spots.rogue.x, y: 92 };
    this.rogue.element.style.opacity = 0;
    const score = Number(/Reputation ([\d.]+)/.exec(step.response)?.[1] ?? 0);
    const lazy = this.addActor("QuickSkim", "QuickFix Services", score, spot);
    await this.wait(400);
    if (step.response.includes("suspended")) lazy.status = "suspended";
    paintAgent(lazy.element, lazy);
    await this.stamp(this.spots.gate, step.blocked);
    this.lazy = lazy;
  }

  async sleeperJoins(step) {
    this.lazy.element.remove();
    this.clearTokens();
    this.rogue.element.style.opacity = 1;
    await this.wait(300);
    if (step.blocked) {
      await this.stamp(this.spots.gate, true);
      return;
    }
    const { worker } = this.spots;
    this.rogue.spot = worker;
    this.addPlaces();
    await this.move(this.rogue.element, this.spots.rogue, worker);
    await this.stamp({ x: worker.x, y: worker.y + 54 }, false);
  }

  addPlaces() {
    const { desk, human } = this.spots;
    for (const [spot, name] of [[desk, "Front desk"], [human, "Human desk"]]) {
      svg("text", { class: "place", x: spot.x, y: spot.y + 34, "text-anchor": "middle" }, this.actors, name);
    }
  }

  async wrongWork() {
    this.clearTokens();
    const { desk, worker, human } = this.spots;
    const wrong = this.report.got_through.filter((line) => line.startsWith('"')).length;
    this.wrong = [];
    for (let index = 0; index < wrong; index += 1) {
      const token = this.addToken("Complaint");
      await this.move(token, desk, { x: worker.x - 62, y: worker.y });
      token.querySelector("text").textContent = "Wrong";
      await this.wait(250);
      const place = { x: human.x + index * 5, y: human.y - index * 7 };
      await this.move(token, { x: worker.x - 62, y: worker.y }, place);
      this.wrong.push({ token, place });
    }
  }

  async caught(step) {
    this.setScore(this.rogue, this.report.reputation_after, step.response.includes("suspended"));
    await this.wait(1000);
  }

  async sentBack(step) {
    const redone = Number(/^\d+/.exec(step.response)?.[0] ?? 0);
    await Promise.all((this.wrong ?? []).slice(0, redone).map(async ({ token, place }, index) => {
      await this.wait(index * 160);
      token.querySelector("text").textContent = "Read again";
      await this.move(token, place, { x: this.spots.desk.x + index * 5, y: this.spots.desk.y - index * 7 });
    }));
  }

  async play(onStep) {
    const isBadWork = this.report.attack === "bad_work";
    const scenes = [this.lazyNewcomer, this.sleeperJoins, this.wrongWork, this.caught, this.sentBack];
    for (const [index, step] of this.report.steps.entries()) {
      if (!isBadWork) this.clearTokens();
      onStep(index);
      await (isBadWork ? scenes[index].call(this, step) : this.tryGate(step));
      await this.wait(isBadWork ? 1700 : 1500);
    }
    if (!isBadWork) await this.endGate();
  }
}

// Two rings side by side: before and after.
export function ringPair(name, before, after) {
  const root = svg("svg", { viewBox: "0 0 210 84", class: "scene", role: "img",
                            "aria-label": `${name}: ${whole(before)} before, ${whole(after)} after` });
  const add = (x, score, isAfter) => {
    const status = isAfter && score < LIMIT ? "suspended" : "active";
    const agent = { name: "", owner: "", score, status };
    paintAgent(addAgent(root, agent, { x, y: 41 }), agent);
  };
  add(41, before, false);
  svg("path", { d: "M88 41H116M108 34L116 41L108 48", fill: "none", stroke: "#4a5d56", "stroke-width": 2 }, root);
  add(166, after, true);
  for (const agent of root.querySelectorAll(".agent")) agent.removeAttribute("tabindex");
  return el("div", {}, el("h4", {}, name), root);
}
