# Claude Code round 2: Teamwork and attacks

**Read:** main flow and threads in `02_ARCHITECTURE.md`, `04_RULES.md`, all of `05_ATTACKS.md`. **Needs:** Checkpoint 1. **By:** Mon 12:30 PM.

**Codex is writing `api.py` and `services.py` at this moment** and will call your functions by the exact signatures in `03_CONTRACTS.md`. Do not change those signatures. Use `datagen` and `agents/` from round 1 as they are.

## Build
1. `seed.py`: `reset_demo()` creates the schema, loads `datagen.generate()` into the tables, then adds owners and six founding agents, each registered through the normal signed route, then approved by the admin.

| Agent | Skill | Owner |
|---|---|---|
| ReadFast | read | Student Council |
| ClearRead | read | IT Department |
| FairRank | prioritise | Student Affairs |
| QuickRank | prioritise | Quality Office |
| RouteRight | resolve | Admin Office |
| HelpDesk | resolve | Student Council |

   ReadFast and HelpDesk share an owner **on purpose**: when ReadFast leads, the receipt shows HelpDesk left out for that reason. Also add the approved owner QuickFix Services, with no agents.

2. `pipeline.py`: the main flow, retries, hidden tests, trials for newcomers, reviews and recall. The Reader does the searching and choosing.
   - Honest agents give 5 stars for passed work. Keep it simple.
   - `LLMError` marks the step `error`, retries, and costs no reputation.
   - Recall marks steps `recalled`, clears the results that depended on them, and queues the complaint again. Approved ones are only flagged for a human.
3. `control.py`: stop, resume, pause, approve, return. Return costs the agent for the step the human names.
4. `alarm.py`: the forgotten-complaint alarm.
5. `attacks/`: three modules, each with `run() -> AttackReport`, using `db.use_database()` with a temporary file.
6. Commands: `reset`; `demo`, which processes everything and prints the top 10 with reasons, one full trust receipt and the final reputations; and `attack <name>`.

## Watch for
- Recall running in an endless loop, or calling itself while a complaint is being processed
- A stop between the Gemini reply and saving the result
- Attacks reaching into the database instead of going through `NetworkClient`. Reading it for the report is fine; writing is not
- Hidden tests showing up in the complaint queue or the counts

## Tests, in `tests/claude/`
Full flow in offline mode; a failed step goes to another agent; stop during a step discards its result; an LLM error costs nothing; recall repairs the work; the alarm blames the right party and only once; everything listed in `05_ATTACKS.md`.

## Done when
```
python -m pytest tests/base tests/claude -q
python -m sunwai.cli demo
python -m sunwai.cli attack impersonation
python -m sunwai.cli attack fake-reviews
python -m sunwai.cli attack bad-work
```
All work with `LLM_MODE=offline` and give the same results twice in a row. Copy the real attack numbers into `progress/CLAUDE.md`.
