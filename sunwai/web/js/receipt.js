// A trust receipt, written like a real one: who asked, who was considered, who was left out and why.

import { el } from "./dom.js";
import { nameWithSkill, plain } from "./store.js";
import { STATIONS, choiceText, whole } from "./words.js";

function candidateRow(candidate, chosenId) {
  const isChosen = candidate.agent_id === chosenId;
  return el("tr", { class: isChosen ? "won" : "" },
    el("td", {}, isChosen ? "\u2713 " : "", candidate.name, isChosen ? el("span", { class: "sr-only" }, " (chosen)") : ""),
    el("td", { class: "number" }, String(whole(candidate.reputation))),
    el("td", { class: "number" }, String(whole(candidate.rank_score))));
}

export function makeReceipt(receipt) {
  const isBusy = receipt.candidates.some((candidate) => candidate.active_jobs > 0);
  // Those who cannot do this kind of work are only counted, so the real decisions stand out.
  const isUnskilled = (each) => each.reason.includes("does not have the skill");
  const unskilled = receipt.excluded.filter(isUnskilled).length;
  const leftOut = receipt.excluded.filter((each) => !isUnskilled(each)).map((each) => el("p", {}, `${plain(each.reason)}.`));
  if (unskilled) leftOut.push(el("p", {}, `${unskilled} others do not do this kind of work.`));
  return el("article", { class: "receipt" },
    el("h3", {}, `Trust receipt: ${STATIONS[receipt.skill].title}`),
    el("p", { class: "asked" }, `Asked by ${receipt.requested_by === "front desk" ? "the front desk" : receipt.requested_by}`),
    el("table", {},
      el("tr", {}, el("th", {}, "Agent"), el("th", { class: "number" }, "Reputation"), el("th", { class: "number" }, "Rank")),
      ...receipt.candidates.map((candidate) => candidateRow(candidate, receipt.chosen_id))),
    isBusy ? el("p", { class: "hint" }, "Rank is reputation minus a little for other open jobs.") : null,
    leftOut.length ? el("div", { class: "left-out" }, el("b", {}, "Left out"), ...leftOut) : null,
    el("p", { class: "because" }, choiceText(receipt, nameWithSkill(receipt.skill))));
}
