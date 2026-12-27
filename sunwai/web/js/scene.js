// The movement on the map. It only does what it is told; player.js decides when.

import { addStamp, fillSlip, moveTo, svg } from "./draw.js";
import { SLIP, curvePoint } from "./layout.js";
import { Picture } from "./picture.js";
import { shortReason, signed, whole } from "./words.js";

const EASE = "cubic-bezier(0.45, 0, 0.25, 1)";
const SMALL = 0.32; // A slip shrinks to about the size of a sheet on the human desk.
const calm = matchMedia("(prefers-reduced-motion: reduce)");

export class Scene extends Picture {
  isFrozen = false;
  isInstant = false; // True while the player skips ahead.

  // Each movement returns a promise that ends when the movement does.
  animate(element, frames, duration, easing = EASE) {
    if (this.isInstant || document.hidden || !this.host.clientWidth) return Promise.resolve();
    const animation = element.animate(frames, { duration, easing });
    if (this.isFrozen) animation.pause();
    return animation.finished.catch(() => {}); // Cancelled by a redraw: the final place is already set.
  }

  wait(duration) {
    return this.animate(this.root, [], duration);
  }

  freeze() {
    this.isFrozen = true;
    for (const animation of this.root?.getAnimations({ subtree: true }) ?? []) animation.pause();
  }

  thaw() {
    this.isFrozen = false;
    for (const animation of this.root?.getAnimations({ subtree: true }) ?? []) animation.play();
  }

  async travel(slip, from, to, duration, bend = this.layout.bend(from, to)) {
    const element = this.elementOf(slip);
    moveTo(element, to, to.scale);
    if (calm.matches) {
      await this.animate(element, [{ opacity: 0 }, { opacity: 1 }], duration);
      return;
    }
    const frames = Array.from({ length: 13 }, (_, index) => {
      const part = index / 12;
      const { x, y } = curvePoint(from, bend, to, part);
      return { transform: `translate(${x}px, ${y}px) scale(${from.scale + (to.scale - from.scale) * part})` };
    });
    await this.animate(element, frames, duration);
  }

  // Take a slip from wherever it is, and say where that was.
  pickUp(slip) {
    const { place, agentId } = slip;
    const scale = this.layout.slipScale;
    let from = { ...this.trayTop(), scale };
    if (place === "agent") from = { ...this.dockOf(agentId), scale };
    if (place === "human") from = { ...this.sheetSpot(slip), scale: SMALL };
    slip.place = "moving";
    slip.agentId = null;
    if (place === "tray") this.drawTray();
    if (place === "human" || place === "closed") this.drawHuman();
    if (agentId) this.paint(this.agents.get(agentId));
    return from;
  }

  putDown(slip, place, agentId = null) {
    slip.place = place;
    slip.agentId = agentId;
    if (agentId) this.paint(this.agents.get(agentId));
    if (place === "agent") return;
    slip.element?.remove();
    slip.element = null;
    if (place === "tray") this.drawTray();
    this.drawHuman();
  }

  // Show who was considered and who was left out, exactly as the trust receipt says.
  showSearch(receipt) {
    const isNewJob = receipt.skill === "read";
    this.clearLinks((link) => isNewJob || link.skill === receipt.skill);
    const askerId = [...this.agents.values()].find((agent) => agent.name === receipt.requested_by)?.id ?? null;
    for (const agent of this.agents.values()) {
      if (agent.skill !== receipt.skill) continue;
      const candidate = receipt.candidates.find((each) => each.agent_id === agent.id);
      const excluded = receipt.excluded.find((each) => each.agent_id === agent.id);
      if (!candidate && !excluded) continue;
      this.drawLink({
        agentId: agent.id, askerId, skill: receipt.skill, isFair: candidate?.fair_chance ?? false,
        kind: candidate ? "considered" : "left-out", rank: candidate ? whole(candidate.rank_score) : null,
        note: candidate ? `Ranked ${whole(candidate.rank_score)}` : `Left out: ${shortReason(excluded.reason)}`,
      });
    }
  }

  markChosen(agentId, skill) {
    const link = this.links.find((each) => each.agentId === agentId && each.skill === skill);
    if (!link) return;
    link.kind = "chosen";
    link.note = link.isFair ? "Chosen: fair chance" : `Chosen, ranked ${link.rank}`;
    link.path.setAttribute("class", "link chosen");
    link.label.setAttribute("class", "link-note chosen");
    link.label.textContent = link.note;
  }

  async choose({ complaintId, agentId, skill, receipt }, ms) {
    if (receipt) {
      this.showSearch(receipt);
      await Promise.all(this.links.filter((link) => link.skill === skill)
        .flatMap(({ path, label }) => [path, label])
        .map((element) => this.animate(element, [{ opacity: 0 }, { opacity: 1 }], ms * 0.4)));
      this.markChosen(agentId, skill);
    }
    const slip = this.slips.get(complaintId);
    if (slip.agentId !== agentId) {
      const from = this.pickUp(slip);
      await this.travel(slip, from, { ...this.dockOf(agentId), scale: this.layout.slipScale }, ms * 0.6);
    }
    slip.element?.querySelector(".stamp")?.remove();
    this.putDown(slip, "agent", agentId);
  }

  // What the check accepted is written on the slip, then the stamp lands.
  async check({ complaintId, isPassed, learned }, ms) {
    const slip = this.slips.get(complaintId);
    Object.assign(slip, learned);
    const element = this.elementOf(slip);
    fillSlip(element, slip);
    if (learned.category) this.drawHuman(); // One more is known to be about exams, or not.
    const stamp = addStamp(element, isPassed);
    const rest = stamp.style.transform;
    await this.animate(stamp, [{ transform: `${rest} scale(1.8)`, opacity: 0 }, { transform: rest, opacity: 1 }], ms);
  }

  async toHuman({ complaintId, receipt }, ms) {
    if (receipt) this.showSearch(receipt);
    const slip = this.slips.get(complaintId);
    const from = this.pickUp(slip);
    slip.place = "human";
    const to = { ...this.sheetSpot(slip), scale: SMALL };
    slip.place = "moving";
    await this.travel(slip, from, to, ms);
    this.putDown(slip, "human");
    if (slip.level === "urgent") this.ripple(to);
  }

  // An urgent complaint has landed. Nothing waits for this.
  ripple({ x, y }) {
    if (this.isInstant) return;
    const mark = svg("rect", { class: "ripple", x: -13, y: -18, width: 26, height: 36, rx: 3 }, this.layers.floats);
    moveTo(mark, { x, y });
    const at = `translate(${x}px, ${y}px)`;
    const frames = calm.matches ? [{ opacity: 1 }, { opacity: 0 }]
      : [{ transform: at, opacity: 1 }, { transform: `${at} scale(2.4)`, opacity: 0 }];
    this.animate(mark, frames, 700, "ease-out").then(() => mark.remove());
  }

  // A recall sends several at once, one starting just after another.
  async back({ slips }, ms) {
    const gap = (ms * 0.45) / slips.length;
    await Promise.all(slips.map(async (each, index) => {
      await this.wait(index * gap);
      await this.sendBack(each, ms * 0.55);
    }));
  }

  // Along the bottom of the map, so that it reads as going back.
  async sendBack({ complaintId, forgets }, ms) {
    const slip = this.slips.get(complaintId);
    if (slip.place === "tray" || slip.place === "moving") return;
    const from = this.pickUp(slip);
    Object.assign(slip, forgets);
    fillSlip(this.elementOf(slip), slip);
    const to = { ...this.trayTop(), scale: this.layout.slipScale };
    const low = this.layout.height - SLIP.height / 2 - 8;
    const bend = this.layout.isWide ? [{ x: from.x, y: low }, { x: to.x + 120, y: low }]
      : [{ x: 20, y: from.y }, { x: 20, y: to.y }];
    await this.travel(slip, from, to, ms, bend);
    this.putDown(slip, "tray");
  }

  close({ complaintId }) {
    const slip = this.slips.get(complaintId);
    this.pickUp(slip);
    slip.needsHuman = false;
    this.putDown(slip, "closed");
  }

  flag({ complaintId }) {
    const slip = this.slips.get(complaintId);
    slip.needsHuman = true;
    if (slip.element) {
      const stamp = slip.element.querySelector(".stamp");
      fillSlip(slip.element, slip);
      if (stamp) slip.element.append(stamp);
    }
    if (slip.place === "human") this.drawHuman();
  }

  // The ring moves at once and the change rises beside it. Changes on the same job that are
  // on screen together become one number. Nothing waits for this.
  reputation({ agentId, jobId, delta, scoreAfter, isTest }) {
    const agent = this.agents.get(agentId);
    agent.score = scoreAfter;
    this.paint(agent);
    if (this.isInstant) return;
    agent.rise?.element.remove();
    const before = agent.rise?.jobId === jobId ? agent.rise : null;
    const rise = { jobId, total: (before?.total ?? 0) + delta };
    const at = { x: agent.spot.x + 43, y: agent.spot.y - 20 };
    rise.element = svg("g", { class: `rise ${rise.total < 0 ? "down" : "up"}` }, this.layers.floats);
    svg("text", at, rise.element, signed(rise.total));
    if (isTest) svg("text", { class: "why", x: at.x, y: at.y + 14 }, rise.element, "hidden test");
    agent.rise = rise;
    const start = before ? { opacity: 1 } : { opacity: 0 };
    this.animate(rise.element, [start, { opacity: 1, offset: 0.15 }, { opacity: 1, offset: 0.8 }, { opacity: 0 }],
                 1300, "linear").then(() => {
      rise.element.remove();
      if (agent.rise === rise) agent.rise = null;
    });
  }

  async status({ agentId, status }, ms) {
    const agent = this.agents.get(agentId);
    agent.status = status;
    this.paint(agent);
    await this.animate(agent.element.querySelector(".bar"), [{ opacity: 0 }, { opacity: 1 }], ms);
  }
}
