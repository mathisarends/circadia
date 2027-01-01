import json
from collections.abc import Iterable, Mapping
from dataclasses import asdict
from typing import TypedDict

from circadia.calibration import Calibration
from circadia.config import Problem


def print_report(report: Mapping[str, object], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report, ensure_ascii=False))
        return
    if "reason" in report:
        _describe_decision(report)
        return
    for key, value in report.items():
        label = key.replace("_", " ").capitalize()
        match value:
            case dict():
                print(label)
                for name, item in value.items():
                    print(f"  {name:<20} {item}")
            case list():
                print(label)
                for record in value:
                    if isinstance(record, dict):
                        print("  " + "   ".join(str(item) for item in record.values()))
                    else:
                        print(f"  {record}")
            case _:
                print(f"{label:<24} {value if value is not None else '-'}")


def print_calibration(result: Calibration, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(asdict(result)))
        return
    below = result.below_lux
    bright = below + result.hysteresis_lux
    print(
        f"{result.room}  /  {result.samples} sample(s), median {result.median_lux:g} lx"
    )
    print(f"Previous threshold      {result.previous_below_lux:g} lx")
    print(f"Light on entry below    {below} lx")
    print(f"Bright again at         {bright} lx")
    if result.applied:
        print("Saved.")
    else:
        print("Preview only. Add --apply to save it on the next measurement.")


class _ProblemRecord(TypedDict):
    file: str
    line: int
    path: str
    message: str


def records(problems: Iterable[Problem]) -> list[_ProblemRecord]:
    return [
        {
            "file": item.file,
            "line": item.line,
            "path": item.path,
            "message": item.message,
        }
        for item in problems
    ]


def _describe_decision(report: Mapping[str, object]) -> None:
    explanations = {
        "daylight": "There is enough daylight. Leave the lamps off.",
        "occupied": "The room is occupied. Follow the schedule.",
        "mode": "The active mode chooses the scene.",
        "manual": "Keep the manual choice.",
        "manual_lights": "Keep the adjusted lamps. Other lamps follow the room plan.",
        "manual_off": (
            "Keep the lights off until vacancy, override expiry or explicit resume."
        ),
        "paused": "Automatic scene changes are paused.",
        "hands_off": "The schedule leaves the lamps to you.",
        "bridge_offline": "The Zigbee bridge is unavailable. Leave the lamps alone.",
        "vacant": "The room is empty.",
        "unknown_presence": "Waiting for fresh activity reports.",
        "vacancy_countdown": "Waiting for the vacancy timer before switching off.",
        "warning": "Nobody seems to be here. The lamps are dimmed and go out soon.",
        "fading_out": "The room is empty and the lights are fading out.",
        "light_retry": "The last light command failed. Waiting to retry.",
    }
    print(f"{report['room']}  /  {report.get('at', report.get('observed_at'))}")
    if "target" in report:
        action = "Apply scene" if report.get("commands") else "Skipped scene"
        print(f"{action:<24}{report['target']}")
    else:
        print(f"Current scene           {report.get('scene') or '-'}")
        print(f"Scheduled scene         {report['scheduled_scene']}")
    for key in (
        "active",
        "missing_sensors",
        "unreachable_lights",
        "reconcile_at",
        "mode",
        "mode_source",
        "mode_expires_at",
        "adaptive_brightness",
        "adaptive_kelvin",
        "adaptive_at",
        "daylight_source",
        "ambient_at",
        "vacancy_deadline",
        "manual_until",
        "fading_until",
    ):
        value = report.get(key)
        if value:
            label = key.replace("_", " ").capitalize()
            print(
                f"{label:<24}{', '.join(value) if isinstance(value, list) else value}"
            )
    _describe_lamps(report)
    lux = report.get("ambient_lux", report.get("lux"))
    reading = f"{lux} lx" if lux is not None else "unknown"
    threshold = report["threshold_lux"]
    limit = "ignored" if threshold is None else f"threshold {threshold:g} lx"
    print(f"Daylight                {reading} ({limit})")
    upcoming = report.get("next_schedule_change")
    if isinstance(upcoming, dict):
        print(f"Next scheduled scene    {upcoming['scene']} at {upcoming['at']}")
    reason = str(report["reason"])
    print(explanations.get(reason, reason))


def _describe_lamps(report: Mapping[str, object]) -> None:
    rules = report.get("lamp_rules")
    if isinstance(rules, dict):
        if rules:
            print("Lamp                    Rule and scene")
        for lamp, rule in rules.items():
            scene = f" -> {rule['scene']}" if rule.get("scene") else ""
            print(f"  {lamp:<22}{rule['rule']}{scene}")
    holds = report.get("manual_lights")
    if isinstance(holds, dict):
        for lamp, hold in holds.items():
            expiry = f" ({hold['until']})" if hold.get("until") else ""
            changes = ", ".join(hold["properties"]) or "adjusted"
            print(
                f"Manual lamp             {lamp} ({changes}) until "
                f"{hold['release']}{expiry}"
            )
