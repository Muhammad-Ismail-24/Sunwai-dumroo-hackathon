// Turns real events into beats: the small movements the map shows, in order. It never adds one of its own.

const FETCH_AT_MOST = 3; // More complaints than this in one batch will be skipped over anyway.
const CHOOSE = 320;
const CHECK = 130;
const MOVE = 280;
const RECALL = 1000;
const SUSPEND = 500;
const URGENT = 450;

export class BeatMaker {
  constructor(getComplaint) {
    this.getComplaint = getComplaint;
    this.forget();
  }

  forget() {
    this.receiptOf = new Map(); // job -> the receipt of its latest search
  }

  async details(events, isReal) {
    const wanted = ["assigned", "verified", "needs_human"];
    const ids = [...new Set(events.filter((event) => isReal(event.complaint_id) && wanted.includes(event.kind))
      .map((event) => event.complaint_id))].slice(-FETCH_AT_MOST);
    const found = new Map();
    await Promise.all(ids.map(async (id) => found.set(id, await this.getComplaint(id).catch(() => null))));
    return found;
  }

  async make(events, state) {
    const complaints = new Map(state.complaints.map((complaint) => [complaint.id, complaint]));
    const isReal = (id) => complaints.has(id); // Hidden tests are not complaints, so they never get a slip.
    const details = await this.details(events, isReal);
    const beats = [];
    for (const event of events) {
      if (event.kind === "search") this.receiptOf.set(event.job_id, event.data.receipt_id);
      const detail = details.get(event.complaint_id);
      const beat = this.one(event, isReal, {
        complaint: detail?.complaint ?? complaints.get(event.complaint_id),
        receipt: detail?.receipts.find((receipt) => receipt.id === this.receiptOf.get(event.job_id)) ?? null,
      });
      if (!beat) continue;
      if (beat.kind === "reputation" && mergeReputation(beats, beat)) continue;
      if (beat.kind === "back" && beats.at(-1)?.kind === "back") {
        beats.at(-1).slips.push(...beat.slips);
        continue;
      }
      beats.push({ ms: 0, event, complaintId: event.complaint_id, agentId: event.agent_id, ...beat });
      if (event.kind === "verified" && event.data.skill === "resolve") {
        const isUrgent = complaints.get(event.complaint_id).level === "urgent";
        beats.push({ kind: "toHuman", ms: isUrgent ? URGENT : MOVE, isKey: isUrgent, event,
                     complaintId: event.complaint_id, receipt: null });
      }
    }
    return beats;
  }

  one(event, isReal, { complaint, receipt }) {
    const { kind, data } = event;
    if (kind === "reputation") {
      return { kind, agentId: event.agent_id, jobId: event.job_id, delta: data.delta, scoreAfter: data.score_after, isTest: event.reason.includes("hidden test") };
    }
    if (kind === "suspended") return { kind: "status", status: "suspended", ms: SUSPEND, isKey: true };
    if (kind === "paused") return { kind: "status", status: "paused", ms: 200 };
    if (kind === "resumed" && event.agent_id) return { kind: "status", status: "active", ms: 200 };
    if (!isReal(event.complaint_id)) return null;
    const { text, category, score, level } = complaint;
    if (kind === "assigned") return { kind: "choose", ms: CHOOSE, skill: data.skill, receipt, text };
    if (kind === "verified" || kind === "failed_check") {
      let learned = {};
      if (kind === "verified" && data.skill === "read") learned = { category };
      if (kind === "verified" && data.skill === "prioritise") learned = { score, level };
      return { kind: "check", ms: CHECK, isPassed: kind === "verified", text, learned };
    }
    if (kind === "needs_human") {
      const isStuck = event.reason.startsWith("A person has to take over");
      return isStuck ? { kind: "toHuman", ms: MOVE, receipt, text } : { kind: "flag", text };
    }
    if (kind === "recalled" && event.reason.startsWith("Already approved")) return { kind: "flag", text };
    if (kind === "recalled" || kind === "returned") {
      return { kind: "back", ms: RECALL, isKey: true, text,
               slips: [{ complaintId: event.complaint_id, forgets: forgottenFrom(data.skill) }] };
    }
    if (kind === "forgotten") return { kind: "flag", text };
    if (kind === "approved") return { kind: "close" };
    return null;
  }
}

// Work that is taken back is no longer known, from the undone step onwards.
function forgottenFrom(skill) {
  if (skill === "resolve") return {};
  if (skill === "prioritise") return { score: null, level: "" };
  return { score: null, level: "", category: "" };
}

// Several small changes to one agent on the same job are shown as one sum.
function mergeReputation(beats, beat) {
  for (let index = beats.length - 1; index >= 0 && beats[index].kind === "reputation"; index -= 1) {
    if (beats[index].agentId !== beat.agentId || beats[index].jobId !== beat.jobId) continue;
    beats[index].delta += beat.delta;
    beats[index].scoreAfter = beat.scoreAfter;
    beats[index].isTest ||= beat.isTest;
    return true;
  }
  return false;
}
