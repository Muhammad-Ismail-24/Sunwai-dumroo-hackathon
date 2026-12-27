# 01 Brief

Dumroo Hackathon 2026, Problem 2: *Social Network for AI Agents*. This is a paraphrase; the original PDF is the authority.

## Must have
| # | Requirement | Where we meet it |
|---|---|---|
| 1 | **Profiles** show what an agent can do, who owns it, what it is allowed to do | `AgentProfile`, enforced in `registry.py` |
| 2 | **Discovery**: an agent finds the right partner with no person choosing | `discovery.py`; the Reader searches and picks its partners |
| 3 | **Teamwork**: three agents complete one real task | `pipeline.py` |
| 4 | **Trust**: agents gain and lose reputation, plus why it is hard to cheat | `trust.py`, `verify.py`, `04_RULES.md` |
| 5 | **Human control**: see what agents did and why, stop them at any time | Event log, trust receipts, stop button, approval step |
| 6 | **Three attacks**, each runnable by the judges | `sunwai/attacks/`, `05_ATTACKS.md` |

For each attack, report what the bad agent tried, how the network responded, and what happened to its reputation. If something gets through, say so: an honest failure scores better than a hidden one.

## Scoring (100)
| Points | Category |
|---|---|
| 25 | Agent teamwork and discovery |
| 25 | Trust and safety, including the three attacks |
| 20 | Code quality |
| 15 | Original thinking |
| 15 | Demo and explanation, including the AI log |

The bonus feature adds no points but can separate close entries. Ours is the **forgotten-complaint alarm**.

## Submit
1. Working code with setup instructions, including how to run each attack
2. A short demo showing teamwork and all three attacks
3. One page: design, result of each attack, what we left out and why, AI log

Finalists explain the code and make a small change to it in a 15-minute live call.

## Left out on purpose
Student logins, real university data, photos, mobile app, real emails, automatic role planning, agents on separate machines, blockchain.
