// Every request to the server goes through here.

async function request(method, path, body) {
  let response;
  try {
    response = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("The server cannot be reached.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || "The server could not do that.");
  return data;
}

const get = (path) => request("GET", path);
const post = (path, body) => request("POST", path, body);

export const api = {
  state: () => get("/api/state"),
  events: (afterId) => get(`/api/events?after_id=${afterId}`),
  complaint: (id) => get(`/api/complaints/${id}`),
  addComplaint: (text) => post("/api/complaints", { text }),
  approve: (id) => post(`/api/complaints/${id}/approve`),
  returnWork: (id, skill, reason) => post(`/api/complaints/${id}/return`, { bad_skill: skill, reason }),
  attack: (name) => post(`/api/attacks/${name}`),
  run: () => post("/api/run"),
  stop: () => post("/api/stop"),
  resume: () => post("/api/resume"),
  reset: () => post("/api/reset"),
  advanceDay: () => post("/api/clock/advance", { hours: 24 }),
  pauseAgent: (id) => post(`/api/agents/${id}/pause`),
  unpauseAgent: (id) => post(`/api/agents/${id}/unpause`),
};
