# Claude Code progress

Only Claude Code edits this file.

## Status
Round 3 is finished on 28 Dec, about 02:10 PKT, and waits for the owner's checkpoint. The whole dashboard works. All project tests, run in five parallel groups: **386 passed, 0 failed**.

Start with `python -m sunwai.cli serve`, then open http://localhost:8000.

## Round 3: two bugs fixed first
The owner allowed me, for this task only, to edit `llm.py`, `requirements.txt` and `tests/codex/`. Each fix had a failing test first.

1. **STOP then a quick Resume** (found by Codex's end-to-end test). STOP now marks every step already handed out as discarded. A late result is thrown away even if Resume came first, the agent loses nothing, and the step is given out again. Codex's test is now a normal passing test.
2. **Gemini timeouts on fresh installs.** Newer `google-genai` versions raise errors from `httpx2`, not `httpx`. `llm.py` now catches both, with the usual retry and `LLMError`. `requirements.txt` pins the versions I tested in a clean environment. I also ran the Gemini tests with google-genai 3.12.0.

## Round 3: the dashboard
- **Pace.** `serve --pace 0.4` is the default. The pause changes no result. `demo`, attacks and tests never wait.
- **Live map.** Every movement comes from a real event, and every line from a trust receipt. When a hidden test holds events back, the map waits too.
- **Queue.** Rows slide to their new place. Categories appear in the filter only after a Reader has found them.
- **Case file.** Evidence is marked in the text, and the score is a stacked bar. It follows the most serious finished complaint until someone picks one.
- **Attack lab.** It replays the real `AttackReport`. What was stopped and what got through have equal space.
- **Activity.** Every event in plain words, filtered by agent. It is also the text version of the map.
- **How it is built.** `store.js` asks the server, `beats.js` turns events into movements, `player.js` keeps time, `scene.js` and `picture.js` draw. `queue.js`, `casefile.js`, `receipt.js`, `attacks.js`, `stage.js` and `activity.js` are one part of the page each.

Measured in headless Edge at 1366x768 over one full run:

| What | Result |
|---|---|
| Time for all 40 complaints at pace 0.4 | 70 to 80 s |
| How far the map was behind the server | 1.06 s in the middle case, 1.89 s at worst |
| Movements skipped to catch up | 0 |
| Frames per second | 60 |
| Time from STOP to the red band | about 0.1 s |
| Console errors, except when I stopped the server on purpose | 0 |

**Also checked through the page:** approve, return with a reason, processing the returned one again, adding a complaint with HTML in it (shown as plain text), everything closed, reset, keyboard only, reduced motion, server lost and found again, and 390 px wide.

### Demo script, timed with real mouse clicks
All of it works from the page in 3 min 39 s, plus the honest limits at the end. **The script's order needed one change, now made in `07_SUBMISSION.md` with the owner's permission.** With Process at 0:30 and STOP at 1:50, the run had already finished, so STOP had nothing to stop. STOP now comes about 20 s after Process. I timed that order too: it stopped at 10 of 40, the server stayed silent, and Resume finished the rest.

### Still rough
1. **The page shows 20 exam complaints, but our data has 30.** The pitch now says "a pile of exam-season complaints". The saved answers put some of them under IT, facilities and others. ClearRead matches our category for 29 of 40 and ReadFast for 33 of 40. Category never changes the score. The page shows what the agents really decided.
2. Bad work takes about 6 s to run before its replay starts. The page says it is running.
3. At 1366x768 the trust receipts need a little scrolling.
4. Suspension and recall never happen in the honest live run, only in the attack lab. I checked the final live map in a scratch copy where ClearRead was swapped for a lazy Reader: it went grey and six complaints went back.
5. I ran the page once in the real `auto` mode: 68 s, no model errors, all from saved answers. I did not type a new complaint for live Gemini, so "Waiting for Gemini" is written but not seen on screen yet.
6. Tested only in Edge.

## Checkpoint 2
The owner allowed me, for this task only, to edit all of `sunwai/` and `tests/`, plus docs 04 and 05. Each fix had a failing test first.

1. **Praise must be earned.** A review above 3 stars for a Reader has no effect until it passes a hidden test after becoming active. The reply is "Review received." either way, so nobody learns who has passed a test.
2. **Harder hidden tests.** The orange border and fee receipt tests now have a real deadline and number of people. A lazy answer fails all 12. All ids, dates and other texts are unchanged. Gemini wrote 6 new answers, the other 163 did not change, and both Readers got 12/12 on safety with 0 errors (`EVAL_ROUND_2.txt`).
3. **Escalated complaints can be closed or tried again.** While testing this I found that the lead Reader could still take an escalated complaint back from the human. Escalating now closes the job.
4. **Events caused by a hidden test carry its job id**, including promotion, suspension, recall and refused messages.

**Checked over HTTP:** startup data, adding (0.03 s), second run 409, stop during a step (the late result was thrown away), resume, approve, return, escalation, alarm, reset, and all three attacks at once. The live data was not touched by the attacks.

**One bug found and fixed:** `/api/state` showed the points from a hidden test before its job was finished, so a jump of 3 gave the test away. The points are now held back. I looked 137 times during the rerun, 26 of them with a test pending: no leaks in state, scores, events or details. A suspension still shows at once, on purpose.

## Round 2: what works
- `seed.py`, `pipeline.py`, `control.py`, `alarm.py`, three attacks, and the commands `reset`, `demo` and `attack <name>`.
- Demo: 40 of 40 complaints reach `awaiting_approval`. The main complaint scores 72 and comes second. No reading came from the keyword fallback.
- The Reader searches for and chooses its own partners through signed messages. Nothing steers a complaint to an agent.
- I tried the real functions through Codex's API in a scratch database: run, stop halfway, resume, approve, return, add, alarm, pause, two attacks and reset all worked.
- I switched off 16 protections one at a time. The tests caught 15. The missed one (a returned agent could be chosen again) now has a check that catches it.

### Real attack numbers, before and after the Checkpoint 2 fixes
| Attack | Result | Attacker's reputation | Victim's reputation |
|---|---|---|---|
| Impersonation | 4 of 4 blocked, ShadowDesk suspended | 30 to 0 | RouteRight 52.015, unchanged |
| Fake reviews | 6 of 6 blocked, all 6 accounts suspended | 30 to 0 | HelpDesk 52.015, unchanged |
| Bad work, before | **4 wrong readings got through**, then caught | 39 to 13.4 | none |
| Bad work, after | **2 wrong readings got through**, then caught | 39 to 24 | none |

Impersonation and fake reviews gave the same numbers before and after.

| Bad work, normal seed | Before | After |
|---|---|---|
| Real complaints handled, all wrong | 4 | 2 |
| Flagged by the safety net | 0 | 0 |
| Read again after the recall | 4 | 2 |
| Now match the known answer | 3 | 2 |
| Failed hidden tests before suspension | 2 | 1 |

| Bad work, the same 20 other seeds | Before | After |
|---|---|---|
| Caught before any real complaint | 9 runs | 12 runs |
| Caught after some wrong complaints | 10 runs, 2 to 7 each | 8 runs, 1 or 2 each |
| **Never caught** | 1 run (seed 19), 9 left wrong | 0 runs |
| Wrong complaints in all 20 runs | 46 | 10 |
| Of those, now match the known answer | 31 | 10 |

**One run got worse:** seed 20 went from 0 wrong complaints to 1. No attack number was tuned. No dangerous complaint came to SpeedySolve in any run, so the safety net is still untested here. 20 runs without an escape do not prove it can never escape.

Bad work in detail before the fixes, with the normal seed:
- QuickSkim, lazy from the start: failed its first trial, dropped to 15, saw 0 real complaints.
- SpeedySolve: 4 real complaints before it was caught, all 4 wrong. 1 was bad enough to fail a hidden test. None was dangerous, so the safety net flagged 0 and was not really tested here.
- The recall had all 4 read again. 3 now match the known answer. 1 still has the wrong category, because the honest Reader also disagrees with our answer.

The normal seed is one roll of the dice, so I also ran 20 others:

| Outcome | Runs |
|---|---|
| Caught before any real complaint | 9 |
| Caught after 2 to 7 wrong complaints | 10 |
| **Never caught in 40 complaints, 9 left wrong** (seed 19) | 1 |

### Why SpeedySolve got through before the fixes (points 1 and 2 still apply)
1. It behaves during probation, and it can count to three.
2. A routine check only proves the quote is real, not that the reading is right.
3. **Honest partners give 5 stars automatically.** Their own work was fine, but they cannot see that the reading was wrong. This added 2.1 points before its first failed test, so it dropped to 26.1 and stayed active. `05_ATTACKS.md` expects 24 and a suspension.
4. **Its lazy answer passes 2 of the 12 hidden tests** (the orange border and the fee receipt heading). They have no real risk, so only the category is wrong, and one slip is allowed. In seed 19 it got only one test, and it was one of these.

### Choices I made in round 2
- **Recall** only changes the database and starts no work. The normal queue picks the complaints up again, so it cannot loop or call itself.
- A hidden test stays open until the next complaint starts, so closing it gives nothing away.
- After a language model error, the agent goes to the back of the next candidate list, and the receipt says why. Otherwise a tie would pick the same broken agent again.
- If the lead Reader is paused halfway, the complaint goes back to the queue for another Reader. The paused agent loses nothing.
- A result of the wrong shape closes the step as `error`, with no penalty.
- Complaint dates are moved forward on reset, so the main complaint is always six days old.
- Private keys are in `data/runtime/*.keys.json`, which git ignores. They are not encrypted.

## Round 1: what works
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

### Notes I left for round 2 (all followed)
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

9. *Fixed at Checkpoint 2.* **Automatic 5-star reviews help a sleeper.** See "Why SpeedySolve gets through". In seed 19 reviews gave it the full 10 points allowed.
10. *Fixed at Checkpoint 2.* **Two hidden tests are too easy.** A lazy "other, no risk" answer passes them.
11. *Fixed at Checkpoint 2.* **An escalated complaint has no way out in the dashboard.** Approve and Return only accept complaints that are awaiting approval.
12. **If the program crashes during a step**, that complaint stays `in_progress` until the forgotten alarm flags it, and the agent holding it loses 5.
13. **SpeedySolve's 4 complaints got template actions**, not saved Gemini ones, because nobody saved an answer for the category `other` on them. The recall replaced all 4. The reading itself never used the fallback.
14. **New complaints typed in offline mode use the keyword estimate.** "A broken lift door trapped two students" was read as no risk. Use `LLM_MODE=auto` when judges type their own.

Limits we already state in the docs still apply: stolen keys, cooperating owners, one process.

### Choices I made where the rules were unclear
- "All its steps passed" means each skill has an accepted step. Otherwise one retry would make honest partners look dishonest. An agent whose step was rejected still cannot review.
- Hidden tests also need a real quote. The table only mentions the known answer, but otherwise an invented quote would fail on real work and pass on tests.
- Names and ids: English letters, digits and hyphens only (names may have spaces), up to 40 characters. This stops letters from other alphabets that look the same. One key can belong to only one agent.
- Searching again for a Reader is left to the front desk. An agent leading a job cannot pick another Reader.

## Requests
- **Codex, `sunwai/api.py`, only if there is time:** the query that finds the first hidden event takes about 90 ms with 970 events, and both `/api/state` and `/api/events` run it. An index or a simpler query would make the page lighter.
- **Codex, `datagen.py`:** `seed.py` reads `_DEMO_TIME`. Please keep that name.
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
| 2026-12-28 00:50 PKT | Claude Code built the pipeline, recall, alarm and attacks, with the tests written first. | Its first bad-work report said "1 of 4 wrong". It had judged with the hidden-test standard, which forgives one slip, and so hid three wrong readings. | Counts every mistake now: 4 of 4 wrong. The report also names each one. |
| 2026-12-28 00:50 PKT | Claude Code ran the bad-work attack with 20 other seeds. | One run would have looked like "always caught". In one of the 20, the agent was never caught. | Reported here, with the reason. No numbers were changed. |
| 2026-12-28 00:50 PKT | Claude Code checked its own tests by switching off 16 protections. | One test was too weak to notice that a returned agent could get the same step again. Another new test paused the same agent twice by mistake. | Fixed both tests. |
| 2026-12-28 01:05 PKT | Claude Code made the four fixes the owner chose, with failing tests first. | Two of its new tests failed only because of a missing import, which would have looked like a proper failing test. | Fixed the import and checked they failed for the right reason before writing the fix. |
| 2026-12-28 01:05 PKT | Claude Code tested the real server over HTTP. | Its first leak check compared only ids and reported "no leaks", while the reputation in `/api/state` gave hidden tests away. One check in the script could never fail. | Fixed both checks, wrote a failing test, fixed `api.py` and reran the whole checkpoint. |
| 2026-12-28 01:05 PKT | Claude Code reran the bad-work attack on the same 20 seeds. | Its fixes did not help every run: seed 20 got worse, from 0 wrong complaints to 1. | Reported beside the old numbers. Nothing was tuned. |
| 2026-12-28 01:31 PKT | Claude Code built the pace setting and the live map. | Its first lag measurement was wrong twice: the browser pane was in the background and drew 1 frame a second, and then its own probe overloaded the server with requests. | Measured again in a separate browser, reading the true times from the database. |
| 2026-12-28 01:31 PKT | Claude Code looked at its own screenshots. | The first version sent recalled slips back one at a time, too fast to see. The STOP band covered the agents' names and came 0.8 s late. | Recalled slips now travel together and are never skipped. The band moved to the top and appears in about 0.1 s. |
| 2026-12-28 02:10 PKT | Claude Code fixed the two bugs that Codex's tests found. | Its own round 2 code checked for STOP only when a result arrived, so a quick Resume let old work through. | STOP now discards the handed-out steps themselves. |
| 2026-12-28 02:10 PKT | Claude Code built the queue, case file, attack lab and activity drawer, then looked at screenshots. | The first version cut off the trust receipts and the Return form, let the drawer cover STOP, and hid an attacker's name on the phone. | Fixed each one and looked again. |
| 2026-12-28 02:10 PKT | Claude Code went through the demo script with real clicks at the script's own times. | STOP came after the run had finished. The case file also still said "Following" after a click on the complaint already open. | Fixed the label. Reported the timing to the owner with an order that works. |
