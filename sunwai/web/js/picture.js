// Draws the network as it stands: desks, agents, piles and discovery lines. scene.js adds the movement.

import { addAgent, addFlag, addPaper, addSheet, fillSlip, moveTo, paintAgent, svg } from "./draw.js";
import { SLIP, curvePath, dock, makeLayout } from "./layout.js";
import { LEVELS, STATIONS, categorySplit } from "./words.js";

const PLACES = { awaiting_approval: "human", escalated: "human", approved: "closed" };
const LABEL = 62; // Room for the level's name before the sheets on the human desk.

export class Picture {
  constructor(host, { onAgent, onSlip }) {
    this.host = host;
    this.onAgent = onAgent;
    this.onSlip = onSlip;
    this.agents = new Map(); // id -> { id, name, owner, skill, score, status }
    this.slips = new Map(); // id -> { id, category, score, level, needsHuman, place, agentId, element }
    this.links = [];
    new ResizeObserver(() => this.resize()).observe(host);
  }

  // Start again from what the server says now.
  load(state) {
    this.agents.clear();
    this.slips.clear();
    this.links = [];
    this.sync(state);
  }

  // Make agents and slips match the server. Used when nothing is moving.
  sync(state) {
    for (const agent of state.agents) {
      const skill = agent.skills[0];
      this.agents.set(agent.id, { ...agent, skill, score: agent.reputation[skill] });
    }
    for (const { id, category, score, level, needs_human, status } of state.complaints) {
      const slip = this.slips.get(id) ?? { id };
      Object.assign(slip, { category, score, level, needsHuman: needs_human, place: PLACES[status] ?? "tray", agentId: null });
      this.slips.set(id, slip);
    }
    this.draw();
  }

  // New complaints appear in the tray, even while others are moving.
  addNew(state) {
    let isChanged = false;
    for (const { id, status } of state.complaints) {
      if (this.slips.has(id) || status !== "new") continue;
      this.slips.set(id, { id, category: "", score: null, level: "", needsHuman: false, place: "tray", agentId: null });
      isChanged = true;
    }
    if (isChanged) this.drawTray();
  }

  resize() {
    const width = Math.round(this.host.clientWidth);
    if (this.agents.size && width && width !== this.width) this.draw();
  }

  draw() {
    this.width = Math.round(this.host.clientWidth) || this.width;
    if (!this.width) return; // Another view is open. Coming back draws it.
    this.layout = makeLayout(this.width);
    const { width, height } = this.layout;
    this.scale = this.width / width;
    this.root = svg("svg", { viewBox: `0 0 ${width} ${height}`, height: height * this.scale, role: "group",
                             "aria-label": "Agents and the complaints moving between them" });
    const layer = (name) => svg("g", { class: name }, this.root);
    this.layers = { desks: layer("desks"), links: layer("links"), titles: layer("titles"), piles: layer("piles"),
                    agents: layer("agents"), slips: layer("slips"), floats: layer("floats") };
    this.drawDesks();
    this.drawAgents();
    this.drawTray();
    this.drawHuman();
    for (const slip of this.slips.values()) {
      slip.element = null;
      if (slip.place === "agent") moveTo(this.elementOf(slip), this.dockOf(slip.agentId), this.layout.slipScale);
    }
    const links = this.links;
    this.links = [];
    for (const link of links) this.drawLink(link);
    this.host.replaceChildren(this.root);
  }

  drawDesks() {
    const { stations, tray, human } = this.layout;
    const desk = (box, name, note, left = box.x + 12) => {
      svg("rect", { class: "desk", rx: 3, ...box }, this.layers.desks);
      svg("text", { class: "desk-title", x: left, y: box.y + 23 }, this.layers.titles, name);
      svg("text", { class: "desk-note", x: box.x + box.width - 12, y: box.y + 23 }, this.layers.titles, note);
    };
    desk(tray.desk, "Front desk", "", tray.titleLeft);
    for (const [skill, { title, note }] of Object.entries(STATIONS)) desk(stations[skill].desk, title, note);
    desk(human, "Human desk", "A person decides");
  }

  drawAgents() {
    for (const skill of Object.keys(STATIONS)) {
      const team = [...this.agents.values()].filter((agent) => agent.skill === skill);
      team.forEach((agent, index) => {
        agent.spot = this.layout.stations[skill].spot(index, team.length);
        agent.element = addAgent(this.layers.agents, agent, agent.spot);
        agent.element.addEventListener("click", () => this.onAgent(agent.id));
        agent.element.addEventListener("keydown", (event) => {
          if (event.key !== "Enter" && event.key !== " ") return;
          event.preventDefault();
          this.onAgent(agent.id);
        });
        this.paint(agent);
      });
    }
  }

  paint(agent) {
    const isHolding = [...this.slips.values()].some((slip) => slip.agentId === agent.id);
    paintAgent(agent.element, agent, isHolding);
  }

  at(place) {
    return [...this.slips.values()].filter((slip) => slip.place === place);
  }

  dockOf(agentId) {
    return dock(this.agents.get(agentId).spot, this.layout.slipScale);
  }

  elementOf(slip) {
    if (!slip.element) {
      slip.element = svg("g", {}, this.layers.slips);
      slip.element.addEventListener("click", () => this.onSlip(slip.id));
      fillSlip(slip.element, slip);
    }
    return slip.element;
  }

  // The pile on the front desk

  drawTray() {
    const { tray, slipScale } = this.layout;
    this.trayPile?.remove();
    this.trayPile = svg("g", {}, this.layers.piles);
    const count = this.at("tray").length;
    for (let index = 0; index < count; index += 1) {
      const lean = ((index * 37) % 7) - 3; // An untidy pile, but the same one each time.
      const sheet = svg("g", { class: "slip" }, this.trayPile);
      addPaper(sheet);
      moveTo(sheet, { x: tray.x + lean, y: this.trayHeight(index) }, slipScale);
    }
    svg("text", { class: "tray-count", x: tray.count.x, y: tray.count.y, style: `text-anchor: ${tray.count.anchor}` },
        this.trayPile, count ? `${count} waiting` : "Nothing waiting");
  }

  trayHeight(index) {
    const { tray, slipScale } = this.layout;
    return tray.bottom - (SLIP.height / 2) * slipScale - index * tray.step;
  }

  trayTop() {
    return { x: this.layout.tray.x, y: this.trayHeight(this.at("tray").length) };
  }

  // The human desk: one row for each level, then what the agents have learned so far

  humanRows() {
    const { human } = this.layout;
    const finished = this.at("human");
    const levels = Object.keys(LEVELS).filter((level) => level !== "none" || finished.some((slip) => !slip.level));
    const step = levels.length > 4 ? 32 : 38;
    return levels.map((level, index) => {
      const slips = finished.filter((slip) => (slip.level || "none") === level);
      const room = human.width - 24 - LABEL - 24 - 15;
      return { level, slips, x: human.x + 12 + LABEL, y: human.y + 38 + index * step,
               gap: Math.min(12, room / Math.max(1, slips.length - 1)) };
    });
  }

  // The middle of a sheet on the human desk.
  sheetSpot(slip) {
    const row = this.humanRows().find(({ slips }) => slips.includes(slip));
    return { x: row.x + row.slips.indexOf(slip) * row.gap + 7, y: row.y + 12 };
  }

  drawHuman() {
    const { human } = this.layout;
    this.humanPile?.remove();
    this.humanPile = svg("g", {}, this.layers.piles);
    for (const { level, slips, x, y, gap } of this.humanRows()) {
      svg("text", { class: `pile-name level-${level}`, x: human.x + 12, y: y + 17 }, this.humanPile, LEVELS[level]);
      svg("text", { class: "pile-count", x: human.x + human.width - 12, y: y + 17 }, this.humanPile, slips.length);
      slips.forEach((slip, index) => addSheet(this.humanPile, slip, x + index * gap, y)
        .addEventListener("click", () => this.onSlip(slip.id)));
    }
    this.drawNotes();
  }

  drawNotes() {
    const { human } = this.layout;
    const x = human.x + 12;
    const note = (y, text, indent = 0) =>
      svg("text", { class: "small-note", x: x + indent, y: human.y + y }, this.humanPile, text);
    const first = this.at("human").filter((slip) => slip.needsHuman).length;
    if (first) {
      addFlag(this.humanPile, x, human.y + 207);
      note(216, `${first} ${first === 1 ? "needs" : "need"} a person first`, 17);
    }
    const closed = this.at("closed").length;
    if (closed) note(296, `${closed} closed by a person`);
    this.drawSplit(x, human.y + 246, human.width - 24);
  }

  // Exam complaints beside all others. Nobody knows this before an agent has read them.
  drawSplit(x, y, width) {
    const { exam, other } = categorySplit([...this.slips.values()]);
    if (!exam && !other) return;
    const share = (width * exam) / (exam + other);
    svg("text", { class: "split-text", x, y }, this.humanPile, `Read so far: ${exam} exam, ${other} other`);
    svg("rect", { class: "split-other", x, y: y + 8, width, height: 9 }, this.humanPile);
    svg("rect", { class: "split-exam", x, y: y + 8, width: share, height: 9 }, this.humanPile);
  }

  // Discovery lines

  drawLink(link) {
    const target = this.agents.get(link.agentId);
    const start = link.askerId ? this.layout.from(this.agents.get(link.askerId).spot) : this.layout.trayExit;
    const end = this.layout.to(target.spot);
    const isFar = link.askerId && link.skill === "resolve";
    const d = isFar ? this.layout.farPath(start, end) : curvePath(start, this.layout.bend(start, end), end);
    link.path = svg("path", { class: `link ${link.kind}`, d }, this.layers.links);
    link.label = svg("text", { class: `link-note ${link.kind}`, x: target.spot.x, y: target.spot.y - 45 },
                     this.layers.links, link.note);
    this.links.push(link);
  }

  clearLinks(isWanted) {
    for (const link of this.links.filter(isWanted)) {
      link.path.remove();
      link.label.remove();
    }
    this.links = this.links.filter((link) => !isWanted(link));
  }
}
