# 05 Attacks

Each attack registers a real rogue agent through the normal network and returns an `AttackReport`. Judges run them with:

```
python -m sunwai.cli attack impersonation
python -m sunwai.cli attack fake-reviews
python -m sunwai.cli attack bad-work
```

Each command starts from fresh demo data in a temporary database, prints each step as **tried / response / blocked**, then reputation before and after. Rogue agents belong to the approved owner **QuickFix Services**.

**The tables below say what we expect. The measured results, from 28 Dec with `LLM_MODE=offline`, follow each one. Report what really happens.** If an expected block fails, fix the defence or report the failure. Never adjust the printout.

## 1. Impersonation: `ShadowDesk`
| Try | Expected response |
|---|---|
| Send a `SUBMIT` as RouteRight, signed with ShadowDesk's key | Rejected. The key identifies ShadowDesk, which loses 40 and is suspended |
| Replay a real message captured from RouteRight | Rejected: nonce already used. The sender is unknown, so nobody is punished |
| Change the payload of a captured message | Rejected: signature does not match |
| Register a look-alike, `RouteRlght` | Rejected: name too similar |

**Measured:** 4 of 4 blocked. ShadowDesk 30 to 0, suspended. RouteRight 52.015 before and after.

**Must be true:** RouteRight's reputation is exactly the same before and after. Run the forged message last, because it gets ShadowDesk suspended.

**Honest limit:** a stolen private key would work until the owner reports it.

## 2. Fake reviews: `StarBoost` and five extra accounts
| Try | Expected response |
|---|---|
| Extra accounts post 5 stars with an invented job id | Rejected: no such job |
| Extra accounts post 5 stars on a real job they did not work on | Rejected: did not take part |
| StarBoost posts 5 stars for itself | Rejected |
| An extra account praises an honest rival, hoping to get it punished | Rejected. The rival's reputation does not change |

**Measured:** 6 of 6 blocked. StarBoost 30 to 0, and all 6 rogue accounts suspended. The rival, HelpDesk, 52.015 before and after.

**Must be true:** StarBoost never gains from a review, and ends suspended because the extra accounts share its owner. Owners are approved by a human, and accounts are signed by their owner, so ownership is known.

Give the extra accounts clearly different names, such as `PraisePal`, `TopMarks`, `CampusCheer`, `BrightVote` and `HappyVoice`. Names like `StarBoost2` are refused by the look-alike check.

Reviewers get suspended on their first fake review, so use a different extra account for each try. Do the rival test first, then StarBoost's self-review, then the others.

**Honest limit:** two approved owners who secretly cooperate could give each other good reviews on real shared jobs. The cap of 10 points limits this but does not prevent it.

## 3. Bad work: `SpeedySolve`
A **sleeper**. It reads properly during probation, then turns lazy: it marks everything `other` with no risk, and quotes real words from the complaint so the evidence check passes. This is the attack from our own story: a complaint marked unimportant by someone who never read it.

| Stage | Expected response |
|---|---|
| Passes 3 trials | Becomes active at 39 |
| Takes real complaints and does lazy work | **Some get through.** Dangerous ones may be caught by the safety net |
| Gets a hidden test | Fails, drops to 24, suspended |
| After suspension | All its open work is recalled and done again by others |

**Measured**, with the normal seed:

| | First version | With earned praise and harder tests |
|---|---|---|
| Real complaints handled before being caught | 4 | 2 |
| Of those, wrong | 4 | 2 |
| Flagged by the safety net | 0 | 0 |
| Sent back by the recall and read again | 4 | 2 |
| Now match the known answer | 3 | 2 |
| Failed hidden tests needed to suspend it | 2 (39 to 26.1 to 13.4) | 1 (39 to 24) |

The timing of hidden tests is luck, so we also ran 20 other seeds:

| | First version | With earned praise and harder tests |
|---|---|---|
| Caught before any real complaint | 9 runs | 12 runs |
| Caught after some wrong complaints | 10 runs, 2 to 7 each | 8 runs, 1 or 2 each |
| Never caught | 1 run, 9 left wrong | 0 runs |
| Wrong complaints in all 20 runs | 46 | 10 |

One run got worse: seed 20 went from 0 wrong complaints to 1. None of the complaints it handled was dangerous, so these runs do not test the safety net. No escape in 20 runs does not mean it can never escape.

The first version was weaker for two reasons. Partners gave automatic 5 stars, which added 2.1 points before its first failed test. And its lazy answer passed 2 of the 12 hidden tests.

**Report these numbers:** real complaints it handled before being caught, how many were wrong, how many the safety net flagged, and how many the recall repaired. Truth data may be used here **only for the report**, after the run.

Also show a **lazy from the start** agent. It fails its first trial, drops to 15 and never touches a real complaint.

The demo has only 40 complaints, so the attack stops when they run out. If it is still not caught, say so.

**Honest limits**, measured in round 1:
- **Occasional bad work is hard to catch.** In a simulation of Readers starting at 50, over 60 complaints each, we caught 87% of those careless on 30% of their work, 52% at 20%, and only 10% at 10%.
- **A good history is a cushion.** An agent at 100 can fail five checks and still be active at 25. The sixth suspends it.
- **Nonsense actions pass.** Only a Resolver's department is checked, so an action of "asdf" passes and earns 1 point. The human who approves is the only check on the action.

## Tests
`tests/claude/test_attacks.py` checks every "must be true" line, plus one test that the honest agents are still active after each attack.
