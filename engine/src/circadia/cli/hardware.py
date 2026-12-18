import argparse
import json
import sys
from collections.abc import Iterable
from dataclasses import replace
from typing import NamedTuple

from circadia.cli.event_loop import run
from circadia.config import Location
from circadia.files import HomeFile
from circadia.onboarding import draft
from circadia.reconcile import Comparison, Inventory, Proposal, reconcile
from circadia.runtime import discover


class _Answers(NamedTuple):
    accepted: list[str]
    ignored: list[str]


def init(args: argparse.Namespace) -> None:
    if args.output and args.output.exists():
        raise ValueError(f"{args.output} already exists. Use circadia sync or another --output.")
    inventory = _inventory(args)
    location = None
    if args.location:
        location = Location(latitude=args.location[0], longitude=args.location[1])
    result = draft(
        inventory,
        args.timezone,
        args.assign,
        location=location,
        choose=_choose_room if args.interactive else None,
    )
    if args.output:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        with args.output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(result.text)
    if args.json:
        report = {"rooms": result.rooms, "warnings": result.warnings, "yaml": result.text}
        print(json.dumps(report, ensure_ascii=False))
        return
    for warning in result.warnings:
        print(warning, file=sys.stderr)
    if args.output:
        print(f"Created {args.output} for {', '.join(result.rooms)}")
    else:
        print(result.text, end="")


def sync(args: argparse.Namespace) -> None:
    file = HomeFile(args.config)
    home = file.config.home
    scenes = set(home.scenes)
    for room in home.rooms.values():
        scenes.update(room.scenes)
    comparison = reconcile(
        home,
        Inventory.model_validate(_inventory(args)),
        assignments=args.assign,
        taken_scenes=scenes,
        choose=_choose_room if args.interactive else None,
    )
    known = {proposal.key: proposal for proposal in comparison.proposals}
    accepted = list(known) if args.accept == ["all"] else args.accept
    ignored = args.ignore
    if args.interactive:
        accepted, ignored = _review(comparison.proposals)
    if unknown := {*accepted, *ignored} - known.keys():
        raise ValueError(f"There is no proposal {', '.join(sorted(unknown))}.")
    changes: dict[tuple[str, ...], object] = {}
    for key in accepted:
        if key not in ignored:
            changes.update(known[key].changes)
    for key in ignored:
        changes.update(known[key].ignoring)
    known_hints = {(hint.place, hint.message) for hint in file.config.hints}
    file.change(changes)
    file.drop_unused_ids()
    file.save()
    consequences = [
        f"{hint.path}: {hint.message}"
        for hint in file.config.hints
        if (hint.place, hint.message) not in known_hints
    ]
    comparison = replace(comparison, notes=(*comparison.notes, *consequences))
    _print_sync(args, comparison, settled={*accepted, *ignored})


def _inventory(args: argparse.Namespace) -> object:
    if args.inventory:
        return json.loads(args.inventory.read_text(encoding="utf-8-sig"))
    return run(discover(include_hue=True))


def _choose_room(label: str, rooms: tuple[str, ...], default: str | None) -> str | None:
    options = ", ".join(f"{number} {name}" for number, name in enumerate(rooms, 1))
    print(f"{label} -> {options}", file=sys.stderr)
    while True:
        print(f"Room [{default or 'skip'}], '-' to skip: ", file=sys.stderr, end="", flush=True)
        answer = sys.stdin.readline()
        if not answer:
            raise ValueError("Cancelled. Nothing was written.")
        name = answer.strip()
        if not name:
            return default
        if name == "-":
            return None
        if name.isdecimal() and 1 <= int(name) <= len(rooms):
            return rooms[int(name) - 1]
        if name in rooms:
            return name
        print("Enter a listed number or room name.", file=sys.stderr)


def _review(proposals: Iterable[Proposal]) -> _Answers:
    answers: dict[str, list[str]] = {"y": [], "i": [], "": []}
    for proposal in proposals:
        print(f"{proposal.key}: {proposal.message}", file=sys.stderr)
        options = "y to accept, i to ignore for good" if proposal.device else "y to accept"
        print(f"{options}, Enter to skip: ", file=sys.stderr, end="", flush=True)
        answer = sys.stdin.readline().strip().lower()
        answers.get(answer, answers[""]).append(proposal.key)
    return _Answers(accepted=answers["y"], ignored=answers["i"])


def _print_sync(args: argparse.Namespace, comparison: Comparison, *, settled: set[str]) -> None:
    open_ones = [item for item in comparison.proposals if item.key not in settled]
    if args.json:
        records = [{"key": item.key, "message": item.message} for item in open_ones]
        report = {"saved": sorted(settled), "proposals": records, "notes": comparison.notes}
        print(json.dumps(report, ensure_ascii=False))
        return
    for item in open_ones:
        print(f"{item.key:<32} {item.message}")
    for note in comparison.notes:
        print(note, file=sys.stderr)
    if settled:
        print(f"Saved {len(settled)} change(s) to {args.config}.")
    elif open_ones:
        print("Nothing changed. Use --accept KEY, --accept all or --ignore KEY.")
    else:
        print(f"{args.config} matches Hue and Zigbee2MQTT.")
