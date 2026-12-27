# AGENTS.md: read this first

You are a coding agent on **Sunwai**, a 24-hour hackathon entry. **Codex and Claude Code build it at the same time, in the same folder.** Each has its own files. This file is the shared rulebook. Follow it over your own preferences.

## What we are building (30 seconds)
A network where AI agents with **different owners** find each other, prove who they are, and earn trust by handling university complaints together. Complaints are ranked by **how serious they are, not how busy their department is**. The complaints are the demo; **the trust network is the product**.

One complaint flows: **Reader** (Gemini extracts facts) -> **Prioritiser** (applies fixed rules) -> **Resolver** (routes it and drafts an action) -> **human approves**.

It must survive three attacks: impersonation, fake reviews, bad work.

**Deadline: 28 Dec 2026, 6:30 PM Pakistan time (7:00 PM IST).**

## Before you write code
1. Read `PROGRESS.md` (plan), then `progress/CODEX.md` and `progress/CLAUDE.md` (what each agent has done).
2. Read your round file in `docs/parts/`, such as `CODEX_1.md` or `CLAUDE_1.md`.
3. Read only the docs that file lists. You do not need the rest.

| Doc | Holds |
|---|---|
| `docs/01_BRIEF.md` | What the judges ask for and how they score |
| `docs/02_ARCHITECTURE.md` | Modules, who owns each file, main flow |
| `docs/03_CONTRACTS.md` | Data models, function signatures, DB tables, API |
| `docs/04_RULES.md` | Priority, trust, discovery, verification and alarm numbers |
| `docs/05_ATTACKS.md` | The three attacks and expected results |
| `docs/06_UI.md` | Dashboard spec |
| `docs/07_SUBMISSION.md` | Pitch, demo script, one-page write-up |

If docs disagree: 04_RULES wins on numbers, 03_CONTRACTS wins on names and shapes. Follow the winner and report the clash in your progress file.

## Rules you must not break
1. **The LLM only reads and drafts.** It never sets a priority score, a reputation, a permission or an identity result. Those are plain code.
2. **Only `sunwai/llm.py` talks to Gemini.**
3. **Agents never see whether a complaint is a hidden test**, and never see the truth data.
4. **The network never uses truth data for real complaints.** Only for hidden tests. Anything else is cheating in our own demo.
5. **Every network action arrives as a signed envelope**, goes through `NetworkClient`, and is checked. No shortcuts, including in attacks and tests.
6. **Attacks really run** against the same network code as the normal demo. Never print a pretend result.
7. **Every decision writes an event with a plain-English reason.**
8. **All tunable numbers live in `config.py`.** All shared models live in `contracts.py`.
9. **Department and category never affect the priority score.**
10. **Made-up data only.** No real people, emails, posts or payments. Never commit `.env` or private keys.
11. **Everything must run without an API key** using `LLM_MODE=offline`.

## Tech, fixed
Python 3.11+, FastAPI, SQLite (standard `sqlite3`, no ORM), Pydantic v2, PyNaCl (Ed25519), `google-genai`, pytest. UI is plain HTML, CSS and JS with no build step and no CDN. Do not add frameworks, agent libraries, Docker or a frontend toolchain.

The developer uses **Windows**. Use `pathlib`, open text with `encoding="utf-8"`, and give commands that work in PowerShell.

## Code style
- Type hints on public functions; one short docstring each. Functions under about 40 lines.
- No dead code, no commented-out code, no broad `except: pass`.
- The owner must explain and edit this code live in front of judges. Prefer obvious code to clever code.

## Staying in your lane: strict, because another agent is editing this folder right now

| Owner | May create or edit |
|---|---|
| **Shared base** (frozen after Step 0) | `contracts.py`, `config.py`, `db.py`, `clock.py`, `eventlog.py`, `priority.py`, `cli.py`, `requirements.txt`, `.gitignore`, `.env.example`, `tests/conftest.py`, `tests/base/` |
| **Codex** | `datagen.py`, `llm.py`, `agents/`, `services.py`, `api.py`, `commands/data.py`, `commands/llm_tools.py`, `commands/serve.py`, `data/llm_cache.json`, `README.md`, `tests/codex/`, `progress/CODEX.md` |
| **Claude Code** | `network/`, `seed.py`, `pipeline.py`, `control.py`, `alarm.py`, `attacks/`, `web/`, `commands/network.py`, `commands/attacks.py`, `tests/claude/`, `progress/CLAUDE.md` |
| **The human owner only** | Every `.md` file outside `progress/`, except `README.md` |

(Python paths are inside `sunwai/`.)

1. **Never create, edit, move, format or delete a file you do not own.** Not even a one-line fix. Do not run formatters over the whole repo.
2. If you need a change elsewhere, write it under **Requests** in your progress file, work around it if you can, and tell the owner.
3. If the other agent's code does not exist yet, use a small stand-in inside your own `tests/` folder. Never create a stub in their files.
4. **Do not run git commands that change anything** (add, commit, checkout, stash, reset). The human commits at checkpoints.
5. During a round run only your own tests: `python -m pytest tests/base tests/codex -q` or `python -m pytest tests/base tests/claude -q`. The other side may be half-finished.
6. New CLI commands go in your own file in `sunwai/commands/`. `cli.py` finds them by itself.
7. Do not start the next round. The human runs a checkpoint first.

## When you finish a round
1. Run your tests and the "Done when" commands. Do not claim done if they fail.
2. Update your own progress file: what works, known problems, requests, and honest AI log rows, including what you got wrong. The AI log is worth marks.
