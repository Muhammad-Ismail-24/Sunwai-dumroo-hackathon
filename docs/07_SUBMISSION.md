# 07 Submission

## Pitch
The main complaint is a **made-up example**. Never say it happened to you. Say "I" only for things that really did.

> It's exam season at my university, and every office is busy with exams. Now imagine this complaint arrives: the guards were moved to exam duty, the back gate has had nobody for six days, and last night two students were followed to the parking area. It lands under a pile of exam-season complaints, and nobody replies. It isn't less important, just in the wrong queue. So we built Sunwai: a network where agents judge complaints by how serious they are, and lose trust when they ignore one.

## Demo script, about 4 minutes
Check the submission page for the real length limit.

| Time | Show |
|---|---|
| 0:00 | The pitch |
| 0:30 | A pile of exam-season complaints and the hero complaint enter. Press Process |
| 0:50 | About 20 seconds after Process, press **STOP** mid-run, then Resume |
| 1:00 | The queue sorts itself. Open the hero complaint and read its score factors |
| 1:30 | Trust receipt: the Reader chose its partners, and why others were left out |
| 2:10 | Impersonation: blocked, and the victim's reputation is unchanged |
| 2:35 | Fake reviews: blocked |
| 3:00 | Bad work: what got through, how it was caught, the recall |
| 3:35 | Advance time: the forgotten-complaint alarm, and where the idea came from |
| 3:50 | Honest limits |

If the hero complaint does not come first, **do not change the scoring to make it win**. Explain its score. Fair rules are the point.

## One-page write-up
1. **What it is**: two sentences
2. **Design**: the flow, and "the LLM reads, code decides"
3. **Why it is hard to cheat**: hidden tests, recalculated scores, reviews only from real shared jobs, slow gains and quick losses
4. **Attack results**: tried, response, reputation before and after, what got through. Use real numbers from the final run
5. **Bonus**: forgotten-complaint alarm, from our own experience
6. **Limits and what we left out**: from `01_BRIEF.md` and `02_ARCHITECTURE.md`
7. **AI log**: the best 4 or 5 entries from `AI_LOG.md` and both files in `progress/`

## Live call practice
Likely small changes, and where to make them:
- Change a priority weight or level: `config.py`
- Add a priority factor: `priority.py`, `Facts` in `contracts.py`, the Reader prompt
- Add a department or category: `contracts.py`, department table in `config.py`
- Change the suspension limit: `config.py`
- Add a reason to exclude an agent: `discovery.py`

Be ready to explain: what a signature proves, why a nonce stops replays, why hidden tests are needed, and why fake praise does not punish the person praised.

## Final check
- [ ] A fresh copy installs and runs from the README, with no API key
- [ ] All three attack commands work
- [ ] All tests pass
- [ ] No `.env`, keys or `data/runtime` in the upload
- [ ] The pitch presents the hero complaint as an example, with no real names
- [ ] The numbers in the write-up match the final run
- [ ] Submitted by 6:00 PM, leaving 30 minutes spare
