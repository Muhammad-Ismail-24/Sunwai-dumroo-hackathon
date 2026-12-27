"""Inspect fictional demo complaints."""

from argparse import Namespace, _SubParsersAction

from ..config import SEED
from ..datagen import generate


def _show_data(args: Namespace) -> None:
    dataset = generate(args.seed)
    print(f"{len(dataset.complaints)} complaints | {len(dataset.hidden_tests)} hidden tests")
    for complaint in dataset.complaints:
        print(f"{complaint.id}  {complaint.submitted_at.isoformat()}  {complaint.text}")


def add_commands(subparsers: _SubParsersAction) -> None:
    """Register the fictional-data inspection command."""
    command = subparsers.add_parser("show-data", help="Show the fictional demo complaints")
    command.add_argument("--seed", type=int, default=SEED, help="Override the demo seed")
    command.set_defaults(func=_show_data)
