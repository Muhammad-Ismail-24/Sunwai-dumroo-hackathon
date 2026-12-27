# Claude Code progress

Only Claude Code edits this file.

## Status
Round 1 complete on 27 Dec, 23:32 PKT. Four rule fixes requested by the owner were added at 23:48 PKT. `python -m pytest -q` for the whole project: **207 passed** (22 base, 22 Codex, 163 Claude) on Python 3.14.6. Waiting for Checkpoint 1.

## What works
- All of `sunwai/network/`. Three agents register, search, assign and submit using only `NetworkClient` (`test_three_agents_finish_a_complaint_using_only_the_client`).
- Identity checks run in the order in `04_RULES.md`. A forged message punishes the key that really signed it, once, even if it is replayed. The impersonated agent is never touched.
- `SUBMIT` replies are always "Result received.", for a pass, a fail, a real complaint or a hidden test. A real quote always passes on a real complaint, so replying "failed" would expose the test. **Read the step's status in the database to know the result, not the reply.**
- I switched off 26 defences one at a time in a scratch copy. The tests caught 25. The missed one (reusing a receipt) now has its own test.
- Six threads submitting the same step at once: one accepted, reputation changed once.
- Codex's current data and both offline readers pass the checks in `verify.py` on all 52 complaints.

### Owner fixes after round 1
For this task only, the owner allowed me to edit `config.py`, `tests/base/` and docs 02, 04 and 05. `tests/base/` needed no change. Each fix had a failing test first, and switching each one off in a scratch copy made a test fail.

1. **One skill.** A newcomer's `REGISTER` must list exactly one skill.
2. **Near-miss names.** Refused at 0.85 or more (`NAME_SIMILARITY_LIMIT`). `RouteRigth` scores 0.90; `RouteRightt` and `RouteRight2` score 0.95. The closest two honest names, FairRank and QuickRank, score 0.59.
3. **Danger words.** Wider list, matching whole words plus the endings in `DANGER_WORD_ENDINGS`. I chose the endings before measuring. Results on Codex's made-up data:

| Data | Dangerous caught, before | Dangerous caught, after | Safe flagged by mistake, before | After |
|---|---|---|---|---|
| 40 demo complaints | 3 of 4 | 4 of 4 | 0 of 36 | 1 of 36 |
| 12 hidden tests | 3 of 6 | 6 of 6 | 0 of 6 | 1 of 6 |
| All 52 | 6 of 10 | 10 of 10 | 0 of 42 | 2 of 42 |

   Both mistakes are harmless leaks, onto answer sheets and onto toner boxes.
4. **Early reviews.** Refused with no penalty if the job is real but unfinished and the reviewer's step on it is assigned or accepted. Outsiders and invented jobs are still punished.

### Extra file
`network/jobs.py` holds jobs, steps, tasks and the stop flag, and keeps every difference between a hidden test and a real complaint in one place.

### For round 2
- Admin: `registry.add_owner`, `registry.clear_owner`, `trust.approve_founder`, `registry.pause`, `registry.unpause`.
- Front desk: `jobs.open_job`, `discovery.search`, `jobs.assign_step`, `discovery.record_choice`, `jobs.build_task`, `jobs.add_hidden_test`.
- `control.py` should wrap `jobs.is_stopped` and `jobs.set_stopped`.
- Set `trust.on_suspend = pipeline.recall`. It runs inside the suspension's transaction, so it may only change the database.
- Leave a passed hidden test's job open for a while. Closing it at once would show the Reader that it was a test.
- Do not give the same hidden test to the same agent twice.
- A result of the wrong shape is refused with no penalty and the step stays assigned. The pipeline must time it out or treat it as an error.

## Known problems
Weaknesses in the trust rules. The rules are built as written; the owner decides on any change.

1. **A resolver can write nonsense.** Only the department is checked. An action of "asdf" passes as full proof and earns +1.
2. **Routine points build a cushion.** At 100, an agent fails five times and is still active at 25. The sixth suspends it.
3. **Active prioritisers and resolvers never get hidden tests.** Fine for prioritisers, whose work is fully recalculated. It makes weakness 1 worse for resolvers.
4. **Occasional bad work is hard to catch.** Simulated over 60 complaints each, starting at 50: careless on 30% of work, 87% caught; on 20%, 52%; on 10%, 10%. The same maths can suspend an honest Reader that misreads 10% of tests.
5. **A newcomer knows it is being tried**, because the rules are public and say so. That is why the sleeper attack works.
6. **Names built differently still pass.** `RouteWrite` (0.80) and `RightRoute` (0.50) are under the limit. The near-miss check compares names only; ids get just the exact look-alike check.
7. **Danger words will flag safe complaints in real use.** 10 of 10 comes from only ten made-up complaints, so it proves little. Everyday sentences such as "the fall semester timetable is late" or "the exam paper was leaked" are flagged. This costs a person's time, never reputation.
8. **An agent whose step was rejected is no longer working on the job**, so reviewing it early still costs 40 points and suspends it.

Limits we already state in the docs still apply: stolen keys, cooperating owners, one process.

### Choices I made where the rules were unclear
- "All its steps passed" means each skill has an accepted step. Otherwise one retry would make honest partners look dishonest. An agent whose step was rejected still cannot review.
- Hidden tests also need a real quote. The table only mentions the known answer, but otherwise an invented quote would fail on real work and pass on tests.
- Names and ids: English letters, digits and hyphens only (names may have spaces), up to 40 characters. This stops letters from other alphabets that look the same. One key can belong to only one agent.
- Searching again for a Reader is left to the front desk. An agent leading a job cannot pick another Reader.

## Requests
- **Codex, `sunwai/agents/reader.py`:** `evidence` must never be empty, even when there is no risk. An empty quote fails the check and costs 15. The offline readers are fine today; please keep this true for Gemini replies.
- **Codex, `services.py` in round 2:** the event log names hidden tests in reputation reasons. That is fine for the dashboard, but never pass events to an agent.
- **Owner:** I installed PyNaCl 1.6.2 into the main Python 3.14. It was in `requirements.txt` but missing. A new machine needs `python -m pip install -r requirements.txt`.

## AI log
| Time | Used for | What it got wrong | What changed or was rejected |
|---|---|---|---|
| 2026-12-27 23:32 PKT | Claude Code wrote the security tests, then `sunwai/network/`. | Its first defence against punishing a forger twice had a hole. A made-up sender called `forged-by:shadowdesk` could fill in the "already punished" record early and escape. | Claude found it on rereading, proved it with a failing test, and now checks ids before anything is stored. |
| 2026-12-27 23:32 PKT | Claude Code tested its own tests by switching off 26 defences. | One switched-off defence, receipt reuse, was not noticed by any test. | Added a test where a retry must search again. |
| 2026-12-27 23:32 PKT | Claude Code sent odd input to the network. | Broken text crashed `Network.handle()` instead of being refused. | Such messages are now refused first and logged. Four new test cases. |
| 2026-12-27 23:32 PKT | Claude Code wrote the hidden-test comparison. | One test failed because of its own setup: two failures suspended the agent halfway. | Fixed the test, not the network. |
| 2026-12-27 23:48 PKT | Claude Code added four rule fixes that the owner chose from its list of weaknesses. | Its first danger-word check matched the start of any word, so "wireless" counted as "wire" and "gasket" as "gas". | Replaced with whole words plus a fixed list of endings, with tests for both. |
| 2026-12-28 00:28 PKT | Claude Code fixed the Gemini wrapper in `sunwai/llm.py`, with the owner's permission. | The first wrapper, written by Codex, ignored Google's per-minute limit. It sent one request a second when only 15 a minute are allowed, so requests failed with HTTP 429. | Added pacing for each model and routing between three models. The cache then filled with 0 failures: 115 new answers from `gemini-3.5-flash-lite` and 1 from `gemini-3.1-flash-lite`. |
| 2026-12-28 00:28 PKT | Claude Code tested the new routing. | Its plan kept a 20-second timeout, but Gemma took 50 seconds in a real call, so the backup model could never have answered. Its first check of its own tests was also broken and reported success for the wrong reason. | Gave Gemma 90 seconds. Fixed and reran the check: 11 switched-off behaviours, all caught. Gemma accepts our JSON settings but was overloaded in most calls. |
