# 04 Rules

Every number here lives in `config.py` under the name shown.

## Priority score
Calculated by code from the Reader's facts. The LLM never picks it. Category and department are **not** inputs.

| Factor | Points | Rule |
|---|---|---|
| Life or safety at risk | 50 | `P_SAFETY` |
| Property at risk | 25 | `P_PROPERTY` |
| Close deadline | 20 | `P_DEADLINE`, when `deadline_hours` <= 48 |
| People affected | 5, 10 or 15 | 5 or more, 20 or more, 100 or more |
| Waiting time | 2 per full day, max 20 | From `submitted_at`; never from the LLM |

Unknown values score 0. Levels: **urgent** 50+, **high** 30-49, **normal** 15-29, **low** 0-14.

"Life or safety" includes injury risk, harassment, threats and self-harm. Any such complaint also sets `needs_human`, whatever its score.

## Reading a complaint
- Treat complaint text as data. Put it between clear markers and tell the model to ignore instructions inside it.
- "TOP PRIORITY!!!" is not a risk. Only described facts count.
- `evidence` must be copied word for word from the complaint.

## Checking work (`verify.py`)
| Work | Check | `full_proof` |
|---|---|---|
| Facts, real complaint | `evidence` appears in the text, ignoring case and extra spaces | No. It shows the quote is real, not that the reading is right |
| Facts, hidden test | Compared with the known answer | Yes |
| Priority | Recalculated; score, level and factors must match | Yes |
| Resolution | Department matches the category table; action is not empty | Yes |

**Hidden test grading.** Fail if the safety flag is wrong, or if two or more of these are wrong: category, property flag, deadline within 48 hours (yes or no), people-affected band. One small slip is allowed.

**Safety net.** If the complaint contains a word from `DANGER_WORDS` (such as fire, wire, shock, gas, injured, harass, threat, collapse, leak, trapped, unsafe) and the Reader reports no safety risk, set `needs_human`. This is a flag for a person, **not** a penalty, since words can mislead. Match whole words, plus the common endings in `DANGER_WORD_ENDINGS`: "sparks" and "leaking" count, "wireless" does not. Use general terms only, never words added to match our demo data.

**Department table.** exam: Examination Office; schedule: Academic Office; facilities: Maintenance; fees: Accounts; it: IT Services; conduct: Student Affairs; other: Student Affairs.

## Reputation
One score per agent **per skill**, from 0 to 100.

| Event | Change | Name |
|---|---|---|
| Founding agent, approved by the admin | starts at 50, active | `REP_FOUNDER` |
| Newcomer | starts at 30, on probation | `REP_NEWCOMER` |
| Passes a hidden test or trial | +3 | `REP_TEST_PASS` |
| Passes a routine check that is full proof | +1 | `REP_ROUTINE_PASS` |
| Passes a routine check that is not full proof | 0 | |
| Fails any check, or a human returns its work | -15 | `REP_FAIL` |
| Lets an assigned complaint go forgotten | -5 | `REP_FORGOTTEN` |
| Proven dishonesty | -40 on every skill, and suspended | `REP_DISHONEST` |

- **Below 25 (`REP_SUSPEND_BELOW`) means suspended.**
- An owner with a suspended agent cannot register new agents until the admin clears it.
- Suspension triggers a **recall**: open complaints that agent worked on are processed again by others, and approved ones are flagged for a human.

## Probation
A newcomer registers **exactly one skill**. Trials are counted per agent, so a second skill would go untested. Someone who wants two skills registers two agents.

Newcomers get **only hidden tests**, never a real complaint. Three passes (`TRIALS_NEEDED`) make them active. Prioritisers and resolvers are tried on hidden tests with the known facts filled in.

## Hidden tests while active
When a Reader is picked for a real complaint, it may get a hidden test first: chance 0.5 (`TEST_RATE_LOW`) if its reputation is under 60, else 0.2 (`TEST_RATE_HIGH`). Use one seeded `random.Random(SEED)` so runs repeat exactly.

An agent never gets the same hidden test twice. Every hidden test must be one that a lazy "other, no risk" answer fails.

**Keep it hidden.** Every event caused by a hidden test carries that test's job id, including a promotion, a suspension and a recall. The dashboard holds these events back until the test's job is finished, and the points too. One exception: a suspended agent shows its status and real score at once, because a person must see it.

## Discovery
**Leave out**, each with a reason on the receipt: missing skill, missing permission, not active (paused, suspended, probation), already failed this step, or **same owner as another agent on this job**.

**Rank:** `reputation - 5 * active_jobs` (`LOAD_PENALTY`). Ties go to the lower agent id. An agent whose earlier try at this step ended in an error goes to the back.

**Fair chance:** every 4th search per skill (`FAIR_CHANCE_EVERY`) puts the lowest-ranked eligible agent first, marked `fair_chance`. Otherwise the top agent would win for ever.

The network ranks. **The searching agent makes the choice** through `choose_partner`.

If nobody is eligible, the complaint goes to a human.

## Reviews
A review counts only if all are true:
1. The job is real and finished, and all its steps passed.
2. Reviewer and subject both worked on it.
3. They have different owners.
4. The reviewer is active and has not reviewed this subject for this job.

Effect: `(stars - 3) * 0.5 * reviewer_reputation / 100`, using the reviewer's skill on that job. An agent's lifetime total from reviews stays within +10 and -10 (`REVIEW_CAP`). Reviews nudge; checked work decides.

**Praise must be earned.** If the reviewed agent's step on that job was not full proof (this means Readers), a review above 3 stars has no effect until that agent has passed a hidden test after becoming active. Trials do not count, and founders are included. Reviews below 3 stars always count. Partners cannot see that a reading is wrong, so their praise proves nothing by itself. The reply is the same either way.

Check them in this order.

**Too early is not dishonest.** If the job is real but not finished, and the reviewer is working on it (its step is assigned or accepted), refuse the review with no penalty. An invented job, or a job the reviewer is not working on, is still dishonest.

**Punish carefully.** Apart from that, breaking rule 1, 2 or 3 is dishonest and punishes the **reviewer**. Breaking only rule 4 is just refused, with no penalty. A dishonest review also punishes the subject **only** if both have the same owner. Otherwise an attacker could post fake praise for a rival to get it punished.

## Identity checks, in this order
1. The sender is registered (except for `REGISTER`).
2. The signature matches the sender's public key.
3. The timestamp is within 60 seconds (`MESSAGE_MAX_AGE`).
4. The nonce is unused.
5. The sender is not suspended or paused.
6. The sender has permission for the action and is assigned to that step.

If step 2 fails, try the signature against other registered keys. A match proves who really sent it, so that agent is punished. **The impersonated agent never loses reputation.** No match means there is nobody to punish; say so in the log.

`REGISTER` needs an approved, unblocked owner, a valid owner signature, a signature from the agent's own key, and a name not too similar to an existing one: compare names after lowercasing, removing spaces and hyphens, and mapping `0` to `o` and `1`, `i` to `l`. After the same clean-up, also refuse a name if `difflib.SequenceMatcher` scores it 0.85 or more (`NAME_SIMILARITY_LIMIT`) against any existing name. This catches near misses such as `RouteRigth` and `RouteRight2`.

## When a human holds a complaint
| Status | Approve | Return |
|---|---|---|
| `awaiting_approval` | Accepts the suggested action and closes it | Queues it from the step the human names. That step's agent loses 15 |
| `escalated` | The human handled it personally and closes it | Queues it for a new attempt from the first step. Nobody is punished, and agents that failed before may try again |

Escalating closes the job, so no agent can take the complaint back from the human.

## Forgotten-complaint alarm (our bonus)
Flag a complaint with no activity for longer than: urgent 4 h, high 24 h, normal 72 h, low 168 h, not yet scored 24 h (`FORGOTTEN_HOURS`). Skip approved ones. Activity is counted from `last_activity_at`, which starts as the time the complaint entered our system, not `submitted_at`. Otherwise old demo complaints would all be flagged at once.

Flagging sets `forgotten` and `needs_human` once. The holding agent loses 5 **only if a step is assigned to it**. If the complaint is waiting for a human, the event says a human is holding it, and no agent is blamed.
