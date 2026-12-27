# 02 Architecture

One Python process, one SQLite file. Agents are objects that hold their own private key. They reach the network **only** through `NetworkClient`, which signs everything.

```
 complaint -> pipeline (front desk) --discovery--> Reader --> Gemini (llm.py)
                                                    |
                                  Reader searches and picks partners
                                                    v
                                   Prioritiser -> Resolver -> human approval

 Every arrow between agents is a signed envelope:
 agent -> NetworkClient -> identity -> registry (permission) -> action
                                                    |
                              verify -> trust -> eventlog -> dashboard
```

## Files and who owns them
B = shared base (Step 0, then frozen), X = Codex, C = Claude Code.
```
sunwai/
  contracts.py            B  all shared models (copy from 03_CONTRACTS)
  config.py               B  every tunable number, env settings
  db.py                   B  connection, schema, use_database()
  clock.py                B  now(), advance(); lets us demo waiting time
  eventlog.py             B  log(), recent()
  priority.py             B  pure scoring function
  cli.py                  B  finds commands in commands/ by itself
  datagen.py              X  made-up complaints, hidden tests, truth
  llm.py                  X  the only Gemini caller; cache and offline mode
  agents/                 X  base.py, reader.py, prioritiser.py, resolver.py
  services.py             X  the functions the API is allowed to call
  api.py                  X  FastAPI routes, serves web/
  commands/data.py        X  show-data
  commands/llm_tools.py   X  read, warm-cache, eval
  commands/serve.py       X  serve
  network/identity.py     C  keys, sign, verify, replay check
  network/registry.py     C  owners, profiles, permissions, status
  network/discovery.py    C  search, ranking, trust receipt
  network/jobs.py         C  jobs, steps, tasks, stop flag; keeps hidden tests hidden
  network/trust.py        C  reputation changes, reviews, suspension
  network/verify.py       C  checks each kind of work
  network/network.py      C  Network: the single entry point, handle(envelope)
  network/client.py       C  NetworkClient: what an agent holds
  seed.py                 C  loads demo data, owners and six founding agents
  pipeline.py             C  runs complaints, retries, hidden tests, recall
  control.py              C  stop, resume, pause agent, human decisions
  alarm.py                C  forgotten-complaint alarm
  attacks/                C  impersonation.py, fake_reviews.py, bad_work.py
  commands/network.py     C  reset, demo
  commands/attacks.py     C  attack <name>
  web/                    C  index.html, app.js, style.css
tests/base, codex, claude    one folder per owner
data/llm_cache.json       X  committed, so offline mode works
data/runtime/                DB and private keys, git-ignored
```

Imports go one way: `contracts, config` <- `db` <- `clock` <- `eventlog`; then `llm, priority` <- `agents`, and `priority` <- `network`; then `pipeline, control, alarm, seed` <- `attacks, services, api, commands`. `agents` and `network` never import each other. Agents never import `network`, `datagen` or `db`.

## Main flow for one complaint
1. **Front desk** (`pipeline.py`, a service and not an agent) uses discovery to pick a Reader.
2. It may first hand that Reader a **hidden test** that looks like any other complaint.
3. The **Reader** extracts `Facts`, each risk backed by a quote. It sends a signed `SUBMIT`.
4. `verify.py` checks the work. On failure: reputation drops and the front desk picks another Reader.
5. The **Reader sends `SEARCH` for a prioritiser**, picks one, and sends `ASSIGN`. Same for a resolver. The choice and the reasons are saved as a **trust receipt**.
6. The **Prioritiser** submits a `PriorityResult`. The network recalculates it.
7. The **Resolver** submits a `Resolution`. The network checks the department.
8. The complaint becomes `awaiting_approval`. A human approves or returns it. **No agent can close a complaint.**
9. Partners review each other. Reviews only nudge reputation.

A failed step is retried with the next candidate, at most `MAX_RETRIES`, then goes to a human as `escalated`. An **LLM or network error is not bad work**: retry, with no penalty.

## Stopping
`control.is_stopped()` is checked before every step **and again before saving a result**. A Gemini call already in flight may finish, but its result is thrown away.

## Threads
The API starts the pipeline in one background thread. Each thread opens its own SQLite connection (WAL mode). A single write lock lives in `db.py`. `db.use_database(path)` switches database for the current thread only (it uses a `ContextVar`), so an attack in a temporary database never touches the live demo. The stop flag and clock offset are rows in `settings`, so they belong to one database too.

## Honest limits, repeat these to judges
- All agents run in one process, so this shows the protocol, not real isolation between machines.
- A human admin approves owners. That is a central point of trust.
- A careful bad agent can do some damage before a hidden test catches it. We measure how much.
- Approved owners who secretly cooperate are only partly covered.
