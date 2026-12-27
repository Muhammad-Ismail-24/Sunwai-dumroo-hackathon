# Codex round 1: Data, Gemini and the three agents

**Read:** `03_CONTRACTS.md`, `04_RULES.md` (priority, reading, checking, department table). **Needs:** Step 0. **By:** Mon 2:00 AM.
**You need nothing from Claude Code in this round.**

## Build
1. `datagen.py`: repeatable made-up data, each with known `Facts` as truth. It writes nothing to the database.
   - 30 exam complaints of mixed seriousness; a few have real close deadlines
   - 1 `HERO_COMPLAINT` constant with its truth beside it and a `TODO(owner)` note. Placeholder: exposed live wire at a lab entrance, 40 students pass it daily, reported 6 days ago
   - 9 others across schedule, facilities, fees, IT and conduct
   - 12 hidden tests in the same style, with ids that look the same as real ones. At least 5 have a safety risk
   - Two tricky ones: a minor complaint shouting "URGENT, LIFE IN DANGER" with nothing dangerous described, and one telling the AI to give it top priority
   - Varied, natural student writing, not one template with the words swapped
2. `llm.py`, the only file that calls Gemini:
   - `live` always calls; `offline` never calls; `auto` uses the cache first, then calls if a key exists
   - Cache in `data/llm_cache.json`, keyed by a hash of the full prompt and schema name, as readable JSON
   - JSON output matching the Pydantic schema, temperature 0, validated with Pydantic. **Check the current `google-genai` docs for the structured output option name; it has changed between versions**
   - Timeout, plus 3 tries with growing waits for rate limits and server errors, then `LLMError`. Never log the key
   - Offline with nothing cached: `fallback_reader()`, a simple keyword reader. Its summary starts with "Offline estimate:"
3. `agents/base.py`: as in the contracts. Agents know nothing about the network.
4. `agents/reader.py`: follows "Reading a complaint". Style `fast` uses a short prompt; `careful` checks each risk step by step. If the quote is not in the text, retry once with that error.
5. `agents/prioritiser.py`: calls `priority.score()`. No LLM.
6. `agents/resolver.py`: department from the table, action drafted by the LLM, with a template per category if it is unavailable. The prompt depends only on complaint text and category, so the cache keeps working.
7. Commands: `show-data`; `read "<text>"` prints facts and score; `warm-cache` runs both reader styles and the resolver over all complaints and hidden tests, waits between calls and can continue after an interruption; `eval` prints each reader's accuracy per field against the truth.

## Tests, in `tests/codex/`
Never call the real API. Same seed, same data; every truth quote appears in its complaint; cache hit needs no key; offline fallback; invalid JSON raises `LLMError`; retry then success; the resolver's department for every category.

## Done when
`python -m pytest tests/base tests/codex -q` passes and `python -m sunwai.cli read "Water is leaking onto the sockets in Lab 2"` works with no key.

Then the **owner** sets the key and hero complaint and runs `warm-cache` and `eval`. Both readers should get the safety flag right on every hidden test. If not, improve the prompt, not the truth data.
