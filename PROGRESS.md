# Plan and checkpoints

**The human owner edits this file.** Agents write in `progress/CODEX.md` and `progress/CLAUDE.md`.

| When (Pakistan time) | Codex | Claude Code |
|---|---|---|
| Step 0, by Mon 12:00 AM | `STEP_0.md`: shared base | Wait |
| Round 1, by Mon 2:00 AM | `CODEX_1.md`: data, Gemini, three agents | `CLAUDE_1.md`: identity, discovery, trust |
| *Checkpoint 1, then sleep* | | |
| Round 2, by Mon 12:30 PM | `CODEX_2.md`: API | `CLAUDE_2.md`: teamwork, attacks |
| *Checkpoint 2* | | |
| Round 3, by Mon 3:30 PM | `CODEX_3.md`: README, testing | `CLAUDE_3.md`: dashboard |
| *Checkpoint 3, then demo and write-up by 6:00 PM* | | |

**Hard deadline: Mon 28 Dec, 6:30 PM.** If late, cut in this order: dashboard polish, look-alike name check, forgotten-complaint alarm. Never cut an attack, the stop button or offline mode.

## Checkpoint: do this between rounds, with both agents idle
1. `python -m pytest -q` (everything)
2. Read **Requests** in both progress files and give each one to the agent that owns the file. For a shared base file, give it to one agent only, by name
3. Fix failures with the agent that owns the failing file
4. `git add -A`, check that `.env` is not listed, then `git commit -m "round N"`

## Owner to-do
- [ ] Get a Gemini API key and put it in `.env`
- [ ] At Checkpoint 1: replace `HERO_COMPLAINT` in `sunwai/datagen.py` with the real complaint, no real names, and update its truth facts. Then run `warm-cache` and `eval`
- [ ] Check the submission page for the demo format and length
