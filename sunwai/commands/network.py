"""Reset the demo, or run all of it and show the results."""

import json
from argparse import Namespace, _SubParsersAction
from textwrap import shorten

from .. import db, pipeline, seed
from ..contracts import Facts, PriorityResult, Resolution, TrustReceipt
from ..network import registry


def _reset(args: Namespace) -> None:
    seed.reset_demo()
    print("The demo is ready: 40 complaints and six founding agents.")


def _print_top(count: int) -> None:
    rows = [dict(row) for row in db.connect().execute(
        "SELECT * FROM complaints WHERE priority_json IS NOT NULL")]
    rows.sort(key=lambda row: (-json.loads(row["priority_json"])["score"], row["submitted_at"], row["id"]))
    print(f"Top {count} complaints\n")
    for place, row in enumerate(rows[:count], start=1):
        result = PriorityResult.model_validate_json(row["priority_json"])
        flag = "  [needs a human]" if row["needs_human"] else ""
        print(f"{place:2}. {result.score:3} {result.level:6} {shorten(row['text'], 80, placeholder='...')}{flag}")
        print("    " + "; ".join(f"{factor.reason} (+{factor.points})" for factor in result.factors))
        print(f"    Goes to {Resolution.model_validate_json(row['resolution_json']).department}")


def _print_receipt() -> None:
    """Show the last receipt in full: the choice of a resolver, made by a reader."""
    row = db.connect().execute(
        "SELECT receipt_json FROM receipts WHERE skill = 'resolve' ORDER BY rowid DESC LIMIT 1").fetchone()
    receipt = TrustReceipt.model_validate_json(row["receipt_json"])
    print(f"\nA trust receipt: {receipt.requested_by} looked for an agent to {receipt.skill.value}")
    for candidate in receipt.candidates:
        mark = "chosen    " if candidate.agent_id == receipt.chosen_id else "considered"
        print(f"  {mark}  {candidate.name}: {candidate.reason}")
    for excluded in receipt.excluded:
        print(f"  left out    {excluded.reason}")
    print(f"  Why: {receipt.explanation}")


def _print_agents() -> None:
    print("\nFinal reputations")
    scores = {row["agent_id"]: row["score"] for row in db.connect().execute("SELECT * FROM reputation")}
    for agent in sorted(registry.all_agents(), key=lambda agent: (-scores[agent.id], agent.id)):
        print(f"  {agent.name:11} {agent.profile.skills[0].value:10} {scores[agent.id]:6.2f}  "
              f"{agent.status.value}")


def _print_totals() -> None:
    counts = db.connect().execute("SELECT status, COUNT(*) AS total FROM complaints GROUP BY status")
    print("\nComplaints: " + ", ".join(f"{row['total']} {row['status']}" for row in counts))
    facts = [Facts.model_validate_json(row["facts_json"]) for row in db.connect().execute(
        "SELECT facts_json FROM complaints WHERE facts_json IS NOT NULL")]
    estimates = sum(each.summary.startswith("Offline estimate:") for each in facts)
    print(f"Read by keyword fallback instead of a saved answer: {estimates}")


def _demo(args: Namespace) -> None:
    seed.reset_demo()
    pipeline.process_all()
    _print_top(10)
    _print_receipt()
    _print_agents()
    _print_totals()


def add_commands(subparsers: _SubParsersAction) -> None:
    """Register the reset and demo commands."""
    subparsers.add_parser("reset", help="Start the demo again").set_defaults(func=_reset)
    subparsers.add_parser("demo", help="Reset, process everything and show the results").set_defaults(func=_demo)
