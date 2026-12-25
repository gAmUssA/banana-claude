#!/usr/bin/env python3
"""A spending budget that a person approves once, for runs without anybody present.

`set` asks the person to type the total, in a terminal they opened. An agent may
add --approved-in-chat instead, after the person said yes to exactly these amounts
in a question of its own. The script cannot check that yes; it only records it.
`render.py --unattended` then draws on the budget until it is used up or expires.
`show` prints what is left and `stop` ends the budget; both work anywhere.

Limit: like the approval gate, this stops a mistaken agent, not a program that
edits the file below with the user's own rights. The credit limit of the
OpenRouter key is the stop that no program on this computer can move.

Exit codes: 0 done, 1 error, 2 usage, 3 not approved. Results are JSON on stdout.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import sys
import tempfile
import time
from collections.abc import Iterator, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

MAX_DAYS = 90
SCHEMA = "banana-fork.budget.v1"


class BudgetError(Exception):
    pass


def folder() -> Path:
    if os.name != "posix":
        raise BudgetError("Budgets work on macOS and Linux only.")
    import pwd

    # The account database, not $HOME, which a caller could change.
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    return home / ".local/state/banana-providers"


@contextlib.contextmanager
def _locked() -> Iterator[Path]:
    """One process at a time, so that two runs cannot spend the same money."""
    place = folder()
    try:
        place.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = place.lstat()
        if place.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise BudgetError(f"{place} must be a private folder of yours (mode 700).")
        import fcntl

        with (place / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield place / "budget.json"
    except OSError as exc:
        raise BudgetError(f"Cannot use {place}: {exc.strerror}.") from exc


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text("utf-8"))
        if data["schema"] != SCHEMA:
            raise ValueError("schema")
        for name in ("total_usd", "per_image_usd"):
            Decimal(data[name])
        _used(data)
        float(data["expires"])
    except FileNotFoundError as exc:
        raise BudgetError("There is no budget. A person has to set one.") from exc
    except (ValueError, KeyError, TypeError, InvalidOperation) as exc:
        raise BudgetError(
            "The budget file is damaged. A person has to set it."
        ) from exc
    loaded: dict[str, Any] = data
    return loaded


def _store(path: Path, data: dict[str, Any]) -> None:
    descriptor, name = tempfile.mkstemp(dir=path.parent)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(name, path)


def _used(data: dict[str, Any]) -> Decimal:
    return sum((Decimal(run["usd"]) for run in data["runs"].values()), Decimal(0))


def reserve(model: str, limit: Decimal, references: int) -> str:
    """Take the limit of one request out of the budget before it is sent."""
    with _locked() as path:
        data = _load(path)
        left = Decimal(data["total_usd"]) - _used(data)
        if time.time() >= data["expires"]:
            raise BudgetError("The budget has expired. A person has to set a new one.")
        if model not in data["models"]:
            raise BudgetError(f"The budget does not cover {model}.")
        if references and not data["references"]:
            raise BudgetError("The budget does not allow sending reference pictures.")
        if limit > Decimal(data["per_image_usd"]):
            raise BudgetError(
                f"This picture can cost ${limit}, above ${data['per_image_usd']} each."
            )
        if limit > left:
            raise BudgetError(f"This picture can cost ${limit}, but ${left} is left.")
        run = secrets.token_hex(8)
        data["runs"][run] = {
            "model": model,
            "usd": str(limit),
            "state": "reserved",
            "time": int(time.time()),
        }
        _store(path, data)
    return run


def settle(run: str, cost: Decimal) -> str:
    """Replace the reservation with the real cost and return what is left."""
    with _locked() as path:
        data = _load(path)
        if run in data["runs"]:  # Absent when a new budget was set in the meantime.
            data["runs"][run] |= {"usd": str(cost), "state": "settled"}
            _store(path, data)
        return str(Decimal(data["total_usd"]) - _used(data))


def show() -> dict[str, Any]:
    with _locked() as path:
        data = _load(path)
    used = _used(data)
    return {
        "status": "expired" if time.time() >= data["expires"] else "active",
        "total_usd": data["total_usd"],
        "used_usd": str(used),
        "left_usd": str(Decimal(data["total_usd"]) - used),
        "per_image_usd": data["per_image_usd"],
        "models": data["models"],
        "references": data["references"],
        "approved": data.get("approved"),
        "expires": time.strftime("%Y-%m-%d %H:%M", time.localtime(data["expires"])),
        "requests": len(data["runs"]),
        "unknown_cost": sum(r["state"] == "reserved" for r in data["runs"].values()),
    }


def stop() -> dict[str, Any]:
    with _locked() as path:
        path.unlink(missing_ok=True)
    return {"status": "stopped"}


def _dollars(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError("not an amount") from exc
    if not value.is_finite() or value <= 0:
        raise argparse.ArgumentTypeError("must be above zero")
    return value


def ask(args: argparse.Namespace, models: Sequence[str]) -> int:
    in_chat = args.approved_in_chat
    if not in_chat and (
        os.environ.get("CLAUDE_CODE_CHILD_SESSION")
        or not (sys.stdin.isatty() and sys.stdout.isatty())
    ):
        print(
            "Nothing was changed. The person sets a budget in a terminal window they "
            "opened, or says yes to these exact amounts in the chat first.",
            file=sys.stderr,
        )
        return 3
    if not 1 <= args.days <= MAX_DAYS:
        raise BudgetError(f"--days must be 1 to {MAX_DAYS}.")
    chosen = args.model or list(models)
    total = format(args.total, "f")
    print(
        f"Programs on this computer may spend up to ${total} through OpenRouter "
        f"without asking you.\n"
        f"  at most ${format(args.per_image, 'f')} for one picture\n"
        f"  for {args.days} days\n"
        f"  models: {', '.join(chosen)}\n"
        f"  reference pictures may be sent: {'YES' if args.references else 'no'}\n"
        "This replaces any earlier budget. Some costs are estimates, so the credit "
        "limit of the key is the hard stop."
    )
    try:
        answer = (
            total
            if in_chat
            else input(f"Type {total} to approve. Anything else cancels.\n> ").strip()
        )
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer != total:
        print("Cancelled. Nothing was changed.")
        return 3
    with _locked() as path:
        _store(
            path,
            {
                "schema": SCHEMA,
                "total_usd": total,
                "per_image_usd": format(args.per_image, "f"),
                "expires": time.time() + args.days * 86400,
                "models": chosen,
                "references": args.references,
                "approved": "chat" if in_chat else "terminal",
                "runs": {},
            },
        )
    print("The budget is set. End it at any time with: budget.py stop")
    return 0


def main() -> int:
    catalog = Path(__file__).resolve().parents[1] / "references/providers.json"
    entries = json.loads(catalog.read_text("utf-8"))["models"]
    models = list(entries)
    names = {a: name for name in models for a in (name, *entries[name]["aliases"])}
    cli = argparse.ArgumentParser(
        description="Approve a budget once for runs without anybody present",
        epilog="Exit codes: 0 done, 1 error, 2 usage, 3 not approved.",
        allow_abbrev=False,
    )
    verbs = cli.add_subparsers(dest="verb", required=True)
    verbs.add_parser("show", help="print what is left")
    verbs.add_parser("stop", help="end the budget now")
    new = verbs.add_parser("set", help="approve a new budget")
    new.add_argument("--total", type=_dollars, required=True, metavar="USD")
    new.add_argument("--per-image", type=_dollars, required=True, metavar="USD")
    new.add_argument("--days", type=int, required=True)
    new.add_argument(
        "--model",
        action="append",
        choices=list(names),
        metavar="NAME",
        help="repeatable; default: all of them",
    )
    new.add_argument(
        "--references",
        action="store_true",
        help="also allow sending reference pictures",
    )
    new.add_argument(
        "--approved-in-chat",
        action="store_true",
        help="for an agent, only after the person said yes to these exact amounts",
    )
    args = cli.parse_args()
    try:
        if args.verb == "set":
            args.model = args.model and [names[name] for name in args.model]
            return ask(args, models)
        print(json.dumps(show() if args.verb == "show" else stop(), indent=2))
        return 0
    except BudgetError as exc:
        print(json.dumps({"error": "budget", "message": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
