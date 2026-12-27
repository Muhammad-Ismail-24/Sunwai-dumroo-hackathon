# Claude Code round 1: Trust core

**Read:** `03_CONTRACTS.md`, all of `04_RULES.md`, `05_ATTACKS.md`. **Needs:** Step 0. **By:** Mon 2:00 AM; it may run into the morning. **This is the most important part.**

**Codex is writing `datagen.py`, `llm.py` and `agents/` at this moment.** You do not need them. In tests, make your own `Complaint` and `Facts` objects.

## Build
1. `network/identity.py`: Ed25519 keys with PyNaCl, signing, verifying, and nonce and time checks.
2. `network/registry.py`: owners, registration, permissions, status changes, the look-alike name check, and blocked owners.
3. `network/trust.py`: the only code that changes reputation. Every change writes a `reputation_events` row and an event. Handles suspension, dishonesty and reviews.
4. `network/verify.py`: the three check functions. Pure, with no database access. Truth is passed in, and only for hidden tests.
5. `network/discovery.py`: exclude, rank, fair chance, and save a `TrustReceipt` with a one-sentence explanation a student would understand.
6. `network/network.py`: `Network.handle()` runs the identity checks in the order given, then calls one small handler per message type. Every rejection returns a reason and logs `rejected_message`.
7. `network/client.py`: `NetworkClient`.

On suspension, `trust.py` calls a hook that round 2 sets to `pipeline.recall`. This avoids a circular import.

`SUBMIT` handling: check that the sender holds that step, check the work, save it, and update reputation, all in one transaction. If the stop button was pressed, discard the result.

## Watch for
- Changing reputation twice for one step. A second `SUBMIT` for the same step must be rejected.
- Checking the nonce before the signature. An attacker could then burn an honest agent's nonces.
- Any reply to an agent that reveals a hidden test. A test pass and a routine pass must look identical, and trial replies must not say "trial".
- Reviews from an agent that was on the job but whose step was rejected.

## Tests, in `tests/claude/`
- Identity: wrong key, changed payload, replay, old timestamp, unknown sender, victim untouched, correct sender identified
- Permissions: an agent without a permission is refused; no agent can close a complaint
- Trust: every row of the reputation table, limits 0 and 100, suspension at 24 but not at 25, blocked owner
- Discovery: each exclusion reason, ranking, ties, fair chance on every 4th search
- Reviews: all four conditions, the cap, punishing the reviewer but not the rival
- Verify: each check passing and failing, and the grading allowance

## Done when
`python -m pytest tests/base tests/claude -q` passes, and a test registers three agents that search, assign and submit using only `NetworkClient`.
