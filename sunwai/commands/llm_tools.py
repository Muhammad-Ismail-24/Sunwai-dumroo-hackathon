"""Read complaints, populate the response cache, and evaluate both readers."""

import json
import sys
from argparse import Namespace, _SubParsersAction
from collections import Counter

from .. import llm, priority
from ..agents.reader import Reader
from ..agents.resolver import Resolver
from ..contracts import Category, Complaint, Facts
from ..datagen import generate


def _read(args: Namespace) -> int:
    try:
        facts = Reader(args.style).read(args.text)
    except llm.LLMError as error:
        print(error, file=sys.stderr)
        return 1
    result = priority.score(facts, waiting_days=0)
    print(json.dumps({
        "facts": facts.model_dump(mode="json"),
        "priority": result.model_dump(mode="json"),
    }, indent=2, ensure_ascii=False))
    return 0


def _print_switch(old: str, new: str, reason: str) -> None:
    print(f"Switched from {old} to {new}: {reason}", flush=True)


def _warm_complaint(
    complaint: Complaint, readers: tuple[Reader, ...], resolver: Resolver
) -> Counter[str]:
    counts: Counter[str] = Counter()
    categories: set[Category] = set()
    for reader in readers:
        try:
            facts = reader.read(complaint.text, use_fallback=False)
            categories.add(facts.category)
            counts["reader"] += 1
        except llm.LLMUnavailable:
            counts["missing"] += 1
        except llm.LLMKeyError:
            raise
        except llm.LLMError as error:
            counts["failed"] += 1
            print(f"{complaint.id} {reader.style}: {error}", file=sys.stderr)
    for category in sorted(categories, key=lambda category: category.value):
        try:
            resolver.resolve(complaint.text, category, use_fallback=False)
            counts["resolver"] += 1
        except llm.LLMUnavailable:
            counts["missing"] += 1
        except llm.LLMKeyError:
            raise
        except llm.LLMError as error:
            counts["failed"] += 1
            print(f"{complaint.id} resolver ({category.value}): {error}", file=sys.stderr)
    return counts


def _warm_cache(args: Namespace) -> int:
    readers = (Reader("fast"), Reader("careful"))
    resolver = Resolver()
    dataset = generate()
    complaints = dataset.complaints + dataset.hidden_tests
    counts: Counter[str] = Counter()
    llm.on_switch = _print_switch
    already_written = llm.answers_by_model.copy()
    try:
        for index, complaint in enumerate(complaints, start=1):
            counts.update(_warm_complaint(complaint, readers, resolver))
            print(f"Cache progress {index}/{len(complaints)}", flush=True)
    except KeyboardInterrupt:
        print("Interrupted. Rerun with LLM_MODE=auto to reuse saved responses.", file=sys.stderr)
        return 130
    except llm.LLMKeyError as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    print(
        f"Available responses: {counts['reader']} reader, {counts['resolver']} resolver. "
        f"Cache misses without Gemini: {counts['missing']}. Failed requests: {counts['failed']}."
    )
    if counts["missing"]:
        print("Use LLM_MODE=auto with a Gemini API key to fill missing entries.")
    written = llm.answers_by_model - already_written
    print("New answers by model: " + (", ".join(f"{model} {n}" for model, n in written.items()) or "none"))
    return int(bool(counts["failed"]))


def _grade(
    reader: Reader, complaints: list[Complaint], truth: dict[str, Facts], *, report_safety: bool
) -> Counter[str]:
    counts: Counter[str] = Counter()
    for complaint in complaints:
        try:
            result = reader.read(complaint.text)
        except llm.LLMError as error:
            print(f"{complaint.id} {reader.style}: {error}", file=sys.stderr)
            counts["errors"] += 1
            continue
        expected = truth[complaint.id]
        for field, value in result.model_dump().items():
            counts[field] += value == getattr(expected, field)
        if report_safety and result.life_or_safety_risk != expected.life_or_safety_risk:
            print(
                f"{reader.style} safety mismatch, expected {expected.life_or_safety_risk}, "
                f"got {result.life_or_safety_risk}: {complaint.text}",
                file=sys.stderr,
            )
        counts["verbatim_quote"] += bool(result.evidence.strip()) and result.evidence in complaint.text
        counts["offline"] += result.summary.startswith("Offline estimate:")
    return counts


def _eval(args: Namespace) -> int:
    dataset = generate()
    errors = 0
    for reader in (Reader("fast"), Reader("careful")):
        for label, complaints, report_safety in (
            ("demo complaints", dataset.complaints, False), ("hidden tests", dataset.hidden_tests, True),
        ):
            counts = _grade(reader, complaints, dataset.truth, report_safety=report_safety)
            total = len(complaints)
            print(f"{reader.style} | {label} | {counts['offline']} offline estimates, {counts['errors']} errors")
            for field in Facts.model_fields:
                print(f"  {field} (exact): {counts[field]}/{total} ({counts[field] / total:.0%})")
            print(f"  evidence (verbatim in complaint): {counts['verbatim_quote']}/{total}")
            errors += counts["errors"]
    return int(bool(errors))


def add_commands(subparsers: _SubParsersAction) -> None:
    """Register the reader, cache warmer, and evaluation commands."""
    command = subparsers.add_parser("read", help="Extract facts and score a complaint")
    command.add_argument("text")
    command.add_argument("--style", choices=("fast", "careful"), default="fast")
    command.set_defaults(func=_read)
    subparsers.add_parser("warm-cache", help="Cache Gemini responses for the demo").set_defaults(func=_warm_cache)
    subparsers.add_parser("eval", help="Compare both readers against the dataset").set_defaults(func=_eval)
