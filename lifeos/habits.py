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


def sleep_ok(sleep: dict | None, wake_target: str, bed_by: str) -> bool | None:
    if not sleep or not sleep.get("wake"):
        return None
    wake_ok = _minutes(sleep["wake"]) <= _minutes(wake_target) + 10
    bed = sleep.get("bed")
    bed_ok = True if not bed else _bed_minutes(bed) <= _bed_minutes(bed_by) + 15
    return wake_ok and bed_ok


def training_ok(log: dict, planned_rest: bool = False) -> bool | None:
    if log.get("rest_day") or planned_rest:
        return True
    acts = log.get("activities") or []
    if not acts:
        return None
    return sum(a.get("minutes", 0) for a in acts) >= 30


def diet_ok(diet: dict | None, nutrition: dict) -> bool | None:
    if not diet or diet.get("kcal") is None:
        return None
    kcal_ok = diet["kcal"] <= nutrition.get("kcal", 1800) + nutrition.get("kcal_tolerance", 100)
    protein_ok = (diet.get("protein_g") or 0) >= nutrition.get("protein_min_g", 120)
    return kcal_ok and protein_ok


def habit_value(log: dict, habit_id: str) -> dict:
    return (log.get("habits") or {}).get(habit_id) or {}


def minutes_ok(log: dict, habit_id: str, min_minutes: int) -> bool | None:
    v = habit_value(log, habit_id)
    if not v:
        return None
    if v.get("done") is True and "minutes" not in v:
        return True
    return (v.get("minutes") or 0) >= min_minutes


def core_status(log: dict, plan: dict | None = None, prof: dict | None = None) -> dict[str, bool | None]:
    """True = done, False = missed, None = no data yet."""
    prof = prof or store.profile()
    sleep_cfg = prof.get("sleep", {})
    wake_target = (plan or {}).get("wake_target") or sleep_cfg.get("wake_target", "06:00")
    d = date.fromisoformat(log["date"])
    planned_rest = False
    if plan:
        day = (plan.get("days") or {}).get(store.day_key(d), {})
        planned_rest = str(day.get("train", "")).lower().startswith("rest")
    out = {}
    for h in store.habits_config().get("core", []):
        hid = h["id"]
        if hid == "sleep":
            out[hid] = sleep_ok(log.get("sleep"), wake_target, sleep_cfg.get("bed_by", "22:00"))
        elif hid == "training":
            out[hid] = training_ok(log, planned_rest)
        elif hid == "diet":
            out[hid] = diet_ok(log.get("diet"), prof.get("nutrition", {}))
        else:
            out[hid] = minutes_ok(log, hid, h.get("min_minutes", 1))
    return out


def focus_amount(log: dict, habit: dict) -> float:
    """Contribution of one day toward a focus habit's weekly target."""
    v = habit_value(log, habit["id"])
    if not v:
        return 0
    if habit.get("unit") == "minutes":
        return float(v.get("minutes") or (15 if v.get("done") else 0))
    return 1.0 if (v.get("done") or (v.get("minutes") or 0) > 0) else 0.0
