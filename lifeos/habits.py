"""Turn a day's log into habit outcomes."""
from __future__ import annotations

from datetime import date

from . import store


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _bed_minutes(hhmm: str) -> int:
    """Bedtimes after midnight count as late (e.g. 00:30 -> 24:30)."""
    m = _minutes(hhmm)
    return m + 24 * 60 if m < 12 * 60 else m


FULL, PART, MISS = "full", "part", "miss"   # dark green, light green, red


def wake_level(sleep: dict | None, marks: dict) -> str | None:
    if not sleep or not sleep.get("wake"):
        return None
    w = _minutes(sleep["wake"])
    if w <= _minutes(marks.get("wake_full", "05:05")):
        return FULL
    return PART if w <= _minutes(marks.get("wake_part", "05:30")) else MISS


def bed_level(sleep: dict | None, marks: dict) -> str | None:
    if not sleep or not sleep.get("bed"):
        return None
    return FULL if _bed_minutes(sleep["bed"]) < _bed_minutes(marks.get("bed_before", "22:15")) else MISS


def sleep_level(sleep: dict | None, marks: dict) -> str | None:
    """One mark for the night: full if wake and bed both are, part if either one counts."""
    levels = [x for x in (wake_level(sleep, marks), bed_level(sleep, marks)) if x]
    if not levels:
        return None
    if all(x == FULL for x in levels):
        return FULL
    return PART if any(x != MISS for x in levels) else MISS


def training_level(log: dict, planned_rest: bool = False) -> str | None:
    if log.get("rest_day") or planned_rest:
        return FULL
    mins = sum(a.get("minutes", 0) for a in log.get("activities") or [])
    if not mins:
        return None
    return FULL if mins >= 30 else PART


def rest_kcal(body: dict, on: date) -> int | None:
    """Resting burn for a day (Mifflin-St Jeor). COROS daily calories are activity only."""
    if not body.get("weight_kg"):
        return None
    born = date.fromisoformat(str(body["birthday"]))
    age = on.year - born.year - ((on.month, on.day) < (born.month, born.day))
    return round(10 * body["weight_kg"] + 6.25 * body["height_cm"] - 5 * age
                 + (5 if body.get("sex") == "male" else -161))


def diet_level(log: dict, rest: int | None, marks: dict) -> str | None:
    """Calories burned (rest + watch activity) minus eaten. No mark while the day is still
    running, without watch data, or when so little is logged that the food log looks unfinished."""
    eaten = (log.get("diet") or {}).get("kcal")
    active = (log.get("burn") or {}).get("active_kcal")
    if log["date"] >= store.today().isoformat() or eaten is None or active is None or not rest:
        return None
    if eaten < marks.get("min_logged_kcal", 1000):
        return None
    deficit = rest + active - eaten
    if deficit < 0:
        return MISS
    return FULL if deficit >= marks.get("deficit_full", 500) else PART


def habit_value(log: dict, habit_id: str) -> dict:
    return (log.get("habits") or {}).get(habit_id) or {}


def minutes_level(log: dict, habit_id: str, full_minutes: int) -> str | None:
    v = habit_value(log, habit_id)
    if (v.get("minutes") or 0) >= full_minutes:
        return FULL
    return PART if v.get("minutes") or v.get("done") else None


def core_levels(log: dict, plan: dict | None = None, prof: dict | None = None) -> dict[str, str | None]:
    """"full", "part", "miss", or None when there is no data yet."""
    prof = prof or store.profile()
    marks = prof.get("marks", {})
    d = date.fromisoformat(log["date"])
    planned_rest = False
    if plan:
        day = (plan.get("days") or {}).get(store.day_key(d), {})
        planned_rest = str(day.get("train", "")).lower().startswith("rest")
    out = {}
    for h in store.habits_config().get("core", []):
        hid = h["id"]
        if hid == "sleep":
            out[hid] = sleep_level(log.get("sleep"), marks)
        elif hid == "training":
            out[hid] = training_level(log, planned_rest)
        elif hid == "diet":
            out[hid] = diet_level(log, rest_kcal(prof.get("body", {}), d), marks)
        else:
            out[hid] = minutes_level(log, hid, h.get("min_minutes", 1))
    return out


def core_status(log: dict, plan: dict | None = None, prof: dict | None = None) -> dict[str, bool | None]:
    """True = counts (fully or partly), False = missed, None = no data yet."""
    return {k: None if v is None else v != MISS for k, v in core_levels(log, plan, prof).items()}


def focus_amount(log: dict, habit: dict) -> float:
    """Contribution of one day toward a focus habit's weekly target."""
    v = habit_value(log, habit["id"])
    if not v:
        return 0
    if habit.get("unit") == "minutes":
        return float(v.get("minutes") or (15 if v.get("done") else 0))
    return 1.0 if (v.get("done") or (v.get("minutes") or 0) > 0) else 0.0
