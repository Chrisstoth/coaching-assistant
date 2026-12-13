"""Exact swimming arithmetic, so no answer rests on a model doing sums.

Course conversion uses the British Swimming / SPORTSYSTEMS equivalent-time
algorithm (the one behind Swim England's converter), as published in the
Apache-2.0 EquivalentTime package by Chester-le-Street ASC: a turn factor per
event, 1 turn per 100 in a 50m pool and 3 in a 25m pool, the result truncated
to a tenth after adding 0.05. Only 25m <-> 50m pools are covered.
"""
import math
from typing import Optional

from backend.services.target_times import parse_event

# Turn factors by (distance, stroke).
TURN_FACTORS = {
    (50, "Freestyle"): 42.245, (100, "Freestyle"): 42.245, (200, "Freestyle"): 43.786,
    (400, "Freestyle"): 44.233, (800, "Freestyle"): 45.525, (1500, "Freestyle"): 46.221,
    (50, "Breaststroke"): 63.616, (100, "Breaststroke"): 63.616, (200, "Breaststroke"): 66.598,
    (50, "Butterfly"): 38.269, (100, "Butterfly"): 38.269, (200, "Butterfly"): 39.76,
    (50, "Backstroke"): 40.5, (100, "Backstroke"): 40.5, (200, "Backstroke"): 41.98,
    (200, "Individual Medley"): 49.7, (400, "Individual Medley"): 55.366,
}
TURNS_PER_100 = {"LCM": 1, "SCM": 3}


class CalcError(ValueError):
    pass


def seconds(value) -> float:
    """'1:02.45', '62.45', '1.02.45' or a number -> seconds."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip().replace(";", ":")
    if text.count(".") == 2 and ":" not in text:        # 1.02.45
        first, _, rest = text.partition(".")
        text = f"{first}:{rest}"
    parts = text.split(":")
    try:
        if len(parts) == 1:
            return float(parts[0])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError:
        pass
    raise CalcError(f"'{value}' is not a time")


def clock(value: float, decimals: int = 2) -> str:
    """Seconds -> '1:02.45' (or '58.30')."""
    negative = value < 0
    value = round(abs(value), decimals)
    minutes = int(value // 60)
    rest = value - minutes * 60
    width = 3 + decimals if decimals else 2
    text = f"{minutes}:{rest:0{width}.{decimals}f}" if minutes else f"{rest:.{decimals}f}"
    return ("-" if negative else "") + text


def _course(value) -> str:
    text = str(value or "").strip().upper()
    if text in ("SC", "SCM", "25", "25M", "SHORT", "SHORT COURSE"):
        return "SCM"
    if text in ("LC", "LCM", "50", "50M", "LONG", "LONG COURSE"):
        return "LCM"
    raise CalcError(f"'{value}' is not a pool: say SC (25m) or LC (50m)")


def convert(time, event: str, from_course, to_course) -> dict:
    """Equivalent time in the other pool length."""
    source, target = _course(from_course), _course(to_course)
    distance, stroke = parse_event(event)
    factor = TURN_FACTORS.get((distance, stroke))
    if not factor:
        raise CalcError(f"There is no conversion for '{event}' (100 IM is short course only).")
    t = seconds(time)
    if source == target:
        return {"time": clock(t), "seconds": t, "note": "Same pool length; nothing to convert."}
    # To 50m.
    if source == "LCM":
        t50 = t
    else:
        turns = (distance / 100) * (distance / 100) * (TURNS_PER_100[source] - 1)
        t50 = (t + math.sqrt(t * t + 4 * factor * turns)) / 2
    # From 50m.
    turn_value = factor / t50 * (distance / 100)
    result = t50 - turn_value * (distance / 100) * (TURNS_PER_100[target] - 1)
    result = math.floor((result + 0.05) * 10) / 10
    return {
        "from": f"{clock(t)} {source}", "to": f"{clock(result, 1)} {target}", "seconds": result,
        "event": f"{distance} {stroke}",
        "method": "British Swimming equivalent time (Swim England's converter), to a tenth",
    }


def percent_of(time, percent) -> dict:
    t, p = seconds(time), float(percent)
    value = t * p / 100
    return {"time": clock(value), "seconds": round(value, 2),
            "working": f"{clock(t)} x {p:g}% = {clock(value)}"}


def pace(time, distance, per: int = 100) -> dict:
    t, d = seconds(time), float(distance)
    if d <= 0:
        raise CalcError("Distance must be more than 0")
    value = t / d * per
    return {"pace": clock(value), "per": f"{per}m", "working": f"{clock(t)} over {d:g}m = {clock(value)} per {per}m"}


def splits(time, distance, lap: int = 50, second_half_faster_by: float = 0.0) -> dict:
    """Target splits: even, or with the second half faster (negative) or slower
    (a negative number) by so many seconds in total."""
    t, d, lap = seconds(time), int(distance), int(lap)
    if lap <= 0 or d % lap:
        raise CalcError(f"{d}m does not split into {lap}m laps")
    count = d // lap
    if count < 2:
        return {"laps": [clock(t)], "cumulative": [clock(t)]}
    half = count // 2
    shift = float(second_half_faster_by or 0)
    note = None
    if count % 2:
        each = [t / count] * count
        if shift:
            note = "An odd number of laps has no halves, so these are even."
    else:
        # The first half takes (t + shift) / 2, the second (t - shift) / 2.
        each = [((t + shift) / 2) / half] * half + [((t - shift) / 2) / half] * half
    each = [round(x, 2) for x in each]
    each[-1] = round(t - sum(each[:-1]), 2)
    running, total = [], 0.0
    for x in each:
        total += x
        running.append(clock(total))
    out = {"laps": [clock(x) for x in each], "cumulative": running, "lap_length": f"{lap}m"}
    if note:
        out["note"] = note
    return out


def add(times: list) -> dict:
    values = [seconds(t) for t in times or []]
    total = sum(values)
    return {"total": clock(total), "seconds": round(total, 2), "working": " + ".join(clock(v) for v in values)}


def difference(a, b) -> dict:
    x, y = seconds(a), seconds(b)
    diff = x - y
    pct = diff / y * 100 if y else None
    return {"difference": clock(diff), "seconds": round(diff, 2),
            "percent": round(pct, 2) if pct is not None else None,
            "working": f"{clock(x)} - {clock(y)} = {clock(diff)}"}


def sendoff(time, rest) -> dict:
    """A repeat time plus rest, rounded up to the next 5 seconds as coaches set them."""
    value = seconds(time) + seconds(rest)
    rounded = math.ceil(value / 5) * 5
    return {"exact": clock(value, 1), "send_off": clock(rounded, 0),
            "working": f"{clock(seconds(time))} + {seconds(rest):g}s rest = {clock(value, 1)}, "
                       f"set on the next 5s: {clock(rounded, 0)}"}


def set_distance(reps: int, distance: int, rounds: int = 1) -> dict:
    total = int(reps) * int(distance) * int(rounds or 1)
    return {"metres": total, "working": f"{rounds} x {reps} x {distance}m = {total}m" if rounds and int(rounds) > 1
            else f"{reps} x {distance}m = {total}m"}


OPERATIONS = {
    "convert": (convert, ["time", "event", "from_course", "to_course"]),
    "percent_of": (percent_of, ["time", "percent"]),
    "pace": (pace, ["time", "distance"]),
    "splits": (splits, ["time", "distance"]),
    "add": (add, ["times"]),
    "difference": (difference, ["a", "b"]),
    "sendoff": (sendoff, ["time", "rest"]),
    "set_distance": (set_distance, ["reps", "distance"]),
}


def calculate(args: dict) -> dict:
    op = str(args.get("operation") or "")
    if op not in OPERATIONS:
        return {"error": f"Unknown operation; use one of {', '.join(OPERATIONS)}"}
    fn, required = OPERATIONS[op]
    missing = [name for name in required if args.get(name) in (None, "", [])]
    if missing:
        return {"error": f"{op} needs {', '.join(missing)}"}
    optional = {"splits": ["lap", "second_half_faster_by"], "pace": ["per"], "set_distance": ["rounds"]}
    kwargs = {name: args[name] for name in required}
    kwargs.update({name: args[name] for name in optional.get(op, []) if args.get(name) not in (None, "")})
    try:
        return fn(**kwargs)
    except (CalcError, ValueError, TypeError) as exc:
        return {"error": str(exc)}


TOOL = {
    "name": "calculate",
    "description": (
        "Exact swimming arithmetic - use it instead of working sums out yourself, and quote its answer. "
        "operation: convert (time, event, from_course SC|LC, to_course: equivalent time in the other pool, "
        "British Swimming method); percent_of (time, percent); pace (time, distance, per=100); "
        "splits (time, distance, lap=50, second_half_faster_by seconds: target splits); add (times: list); "
        "difference (a, b: a minus b, and as a percent of b); sendoff (time, rest: repeat send-off on the "
        "next 5s); set_distance (reps, distance, rounds). Times like '1:02.45' or '58.3'."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "operation": {"type": "string", "enum": list(OPERATIONS)},
            "time": {"type": "string"}, "event": {"type": "string"},
            "from_course": {"type": "string"}, "to_course": {"type": "string"},
            "percent": {"type": "number"}, "distance": {"type": "integer"}, "per": {"type": "integer"},
            "lap": {"type": "integer"}, "second_half_faster_by": {"type": "number"},
            "times": {"type": "array", "items": {"type": "string"}},
            "a": {"type": "string"}, "b": {"type": "string"}, "rest": {"type": "string"},
            "reps": {"type": "integer"}, "rounds": {"type": "integer"},
        },
        "required": ["operation"],
    },
}
