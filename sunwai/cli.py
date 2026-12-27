"""Discover and dispatch Sunwai commands."""

import argparse
import importlib
import pkgutil
import sys

from . import commands


def main(argv: list[str] | None = None) -> int:
    """Load available commands, then run the requested command or show help."""
    parser = argparse.ArgumentParser(description="Sunwai demo tools")
    subparsers = None
    for module_info in pkgutil.iter_modules(commands.__path__, f"{commands.__name__}."):
        try:
            module = importlib.import_module(module_info.name)
            add_commands = module.add_commands
        except Exception as error:
            print(f"Warning: could not load {module_info.name}: {error}", file=sys.stderr)
            continue
        if subparsers is None:
            subparsers = parser.add_subparsers(dest="command", title="commands")
        add_commands(subparsers)

    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 0
    return args.func(args) or 0


if __name__ == "__main__":
    raise SystemExit(main())
