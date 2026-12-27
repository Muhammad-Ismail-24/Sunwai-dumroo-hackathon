"""Run one of the three attacks and print what really happened."""

from argparse import Namespace, _SubParsersAction

from ..attacks import bad_work, fake_reviews, impersonation

ATTACKS = {"impersonation": impersonation, "fake-reviews": fake_reviews, "bad-work": bad_work}


def _attack(args: Namespace) -> None:
    report = ATTACKS[args.name].run()
    print(f"Attack: {args.name}, by {report.attacker_id}\n")
    for number, step in enumerate(report.steps, start=1):
        print(f"{number}. Tried:    {step.tried}")
        print(f"   Response: {step.response}")
        print(f"   Blocked:  {'yes' if step.blocked else 'NO'}\n")
    print(f"Attacker's reputation: {report.reputation_before:g} before, {report.reputation_after:g} after")
    if report.victim_reputation_before is not None:
        print(f"Victim's reputation:   {report.victim_reputation_before:g} before, "
              f"{report.victim_reputation_after:g} after")
    print("\nWhat got through:")
    for line in report.got_through or ["Nothing"]:
        print(f"- {line}")
    print(f"\n{report.summary}")


def add_commands(subparsers: _SubParsersAction) -> None:
    """Register the attack command."""
    command = subparsers.add_parser("attack", help="Run a real attack in a temporary database")
    command.add_argument("name", choices=ATTACKS)
    command.set_defaults(func=_attack)
