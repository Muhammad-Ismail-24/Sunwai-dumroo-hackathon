// Plain English for what the server sends. No ids or internal names reach the screen.

export const STATIONS = {
  read: { title: "Read", note: "Finds the facts", verb: "read" },
  prioritise: { title: "Prioritise", note: "Fixed rules", verb: "prioritise" },
  resolve: { title: "Resolve", note: "Drafts an action", verb: "resolve" },
};
export const LEVELS = { urgent: "Urgent", high: "High", normal: "Normal", low: "Low", none: "No score" };
export const CATEGORIES = {
  exam: "Exam", schedule: "Schedule", facilities: "Facilities", fees: "Fees", it: "IT", conduct: "Conduct", other: "Other",
};
export const STATUS = { active: "Active", paused: "Paused", suspended: "Suspended", probation: "On trial" };
export const FACTORS = { safety: "Safety", property: "Property", deadline: "Deadline", people: "People", waiting: "Waiting" };
// A word and a look for each step.
export const STEP_STATUS = {
  assigned: ["Working", "other"], verified: ["Checked", ""], rejected: ["Rejected", "rejected"], error: ["No answer", "other"],
  discarded: ["Discarded", "other"], recalled: ["Taken back", "other"],
};
// A title and a look for each kind of event.
export const EVENTS = {
  registered: ["Joined", ""], search: ["Search", ""], assigned: ["Step given", ""], submitted: ["Work handed in", ""],
  verified: ["Checked", ""], failed_check: ["Rejected", "bad"], reputation: ["Reputation", ""], review: ["Review", ""],
  needs_human: ["Needs a person", "person"], forgotten: ["Forgotten", "person"], suspended: ["Suspended", "bad"],
  recalled: ["Sent back", ""], returned: ["Returned by a person", "person"], approved: ["Closed by a person", ""],
  stopped: ["All agents stopped", "bad"], resumed: ["Working again", ""], paused: ["Paused", ""], promoted: ["Trusted", ""],
  rejected_message: ["Message refused", "bad"], llm_error: ["No answer from the model", ""],
};
export const PERMISSIONS = {
  read_complaint: "read complaints",
  search_network: "search the network",
  write_facts: "write facts",
  write_score: "write scores",
  propose_action: "propose an action",
};
const MODES = { offline: "Saved answers, offline", auto: "Saved answers, then Gemini", live: "Gemini, live" };

export function modeText(state) {
  const mode = MODES[state.llm_mode] ?? state.llm_mode;
  return state.pace > 0 ? `${mode}. Slowed for viewing` : mode;
}

// Turns a long exclusion reason from the trust receipt into a few words for the map.
export function shortReason(reason) {
  if (reason.includes("same owner")) return "same owner";
  if (reason.includes("already failed")) return "failed this step";
  if (reason.includes("already working")) return "already on this job";
  if (reason.includes("suspended")) return "suspended";
  if (reason.includes("paused")) return "paused";
  if (reason.includes("probation")) return "still on trial";
  if (reason.includes("permission")) return "no permission";
  return "cannot do this";
}

// Every score on the page is rounded here, so the ring and the words never disagree.
// Just under 25 stays 24, because the agent is below the line.
export function whole(score) {
  return score < 25 ? Math.floor(score) : Math.round(score);
}

export function signed(change) {
  return `${change < 0 ? "\u2212" : "+"}${Number(Math.abs(change).toFixed(1))}`;
}

// The server's words with whole numbers: "reputation 54.0805" becomes "reputation 54".
// A change keeps one decimal, because "+0.2" must not become "+0".
export function tidy(text) {
  return text.replace(/[+-]?\d+\.\d+/g, (number) => (/^\d/.test(number) ? whole(Number(number)) : signed(Number(number))));
}

// How many of these complaints are known to be about exams, and how many are not.
export function categorySplit(complaints) {
  const known = complaints.filter((complaint) => complaint.category);
  const exam = known.filter((complaint) => complaint.category === "exam").length;
  return { exam, other: known.length - exam };
}

const listed = (names) => new Intl.ListFormat("en-GB").format(names);

function onlyChoice(chosen, excluded) {
  if (!excluded.length) return `${chosen.name} was chosen: no other agent does this step.`;
  const reasons = excluded.map((each) => `${each.name} (${shortReason(each.reason)})`);
  return `${chosen.name} was chosen: ${listed(reasons)} ${reasons.length === 1 ? "was" : "were"} left out.`;
}

// One short sentence from a trust receipt: who was chosen, and what decided it.
export function choiceText(receipt, nameOf) {
  const chosen = receipt.candidates.find((each) => each.agent_id === receipt.chosen_id);
  if (!chosen) return "Nobody could be chosen for this step.";
  const others = receipt.candidates.filter((each) => each !== chosen);
  if (!others.length) {
    return onlyChoice(chosen, receipt.excluded.map((each) => ({ name: nameOf(each.agent_id), reason: each.reason }))
      .filter((each) => each.name));
  }
  const rival = others.reduce((best, each) => (each.reputation > best.reputation ? each : best));
  const [mine, theirs] = [whole(chosen.reputation), whole(rival.reputation)];
  if (chosen.fair_chance) {
    return `${chosen.name} was chosen: now and then the lowest-ranked agent gets a fair chance. `
      + `Reputation ${mine}, against ${theirs} for ${rival.name}.`;
  }
  if (rival.reputation > chosen.reputation && rival.rank_score <= chosen.rank_score) {
    const count = rival.active_jobs;
    return `${chosen.name} was chosen: reputation ${mine}, against ${theirs} for ${rival.name}, `
      + `which is busy with ${count} other ${count === 1 ? "job" : "jobs"}.`;
  }
  if (rival.reputation === chosen.reputation) return `${chosen.name} was chosen: a tie with ${rival.name}, both at reputation ${mine}.`;
  if (mine === theirs) return `${chosen.name} was chosen: just ahead of ${rival.name}, both near reputation ${mine}.`;
  return `${chosen.name} was chosen: reputation ${mine}, against ${theirs} for ${rival.name}.`;
}

// "ClearRead, read step: The quote is real." becomes "ClearRead's work was checked. The quote is real."
export function checkText(name, event) {
  const finding = event.reason.slice(event.reason.indexOf(": ") + 2);
  const result = event.kind === "verified" ? "was checked" : "was rejected";
  return `${name}'s work ${result}. ${finding}`;
}

