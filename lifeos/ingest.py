"""Merge data pulled from connectors (COROS, Strava, Fuel & Body) and manual ticks into day logs.

Connector data is fetched by Claude (MCP tools) and written to data/inbox/*.json in the
normalized shapes below, then `lifeos ingest <file>` merges it. Re-ingesting is idempotent.

sleep:      {"kind": "sleep", "items": [{"date": "2026-12-13", "bed": "00:23", "wake": "09:26",
             "asleep_min": 491, "score": 84}]}        # date = wake-up day
activities: {"kind": "activities", "items": [{"id": "213", "date": "2026-12-13", "start": "18:22",
             "sport": "Swim", "minutes": 36, "distance_km": 1.5}]}
diet:       {"kind": "diet", "items": [{"date": "2026-12-13", "kcal": 1750, "protein_g": 131,
             "carbs_g": 210, "fat_g": 48, "fiber_g": 38}]}
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from . import store


def merge_sleep(items: list[dict], source: str = "coros") -> list[str]:
    touched = []
    for it in items:
        d = date.fromisoformat(it["date"])
        log = store.load_log(d)
        log["sleep"] = {k: it.get(k) for k in ("bed", "wake", "asleep_min", "score")} | {"source": source}
        store.save_log(log)
        touched.append(d.isoformat())
    return touched


def _is_duplicate(a: dict, others) -> bool:
    """Same sport starting within 3 minutes of an already-kept activity with another id."""
    def mins(hhmm):
        h, m = (hhmm or "00:00").split(":")[:2]
        return int(h) * 60 + int(m)
    for o in others:
        if o.get("id") == a.get("id"):
            continue
        if o.get("sport") == a.get("sport") and abs(mins(o.get("start")) - mins(a.get("start"))) <= 3:
            return True
    return False


def merge_activities(items: list[dict], source: str = "strava") -> list[str]:
    touched = []
    by_day: dict[str, list[dict]] = {}
    for it in items:
        by_day.setdefault(it["date"], []).append(it)
    for day, acts in by_day.items():
        log = store.load_log(date.fromisoformat(day))
        existing = {a.get("id"): a for a in log.get("activities", []) if a.get("id")}
        manual = [a for a in log.get("activities", []) if not a.get("id")]
        for a in acts:
            if _is_duplicate(a, existing.values()):
                continue  # same session recorded twice (watch + app)
            existing[a.get("id") or f"{a['date']}-{a.get('start')}"] = {
                "id": a.get("id"), "start": a.get("start"), "sport": a.get("sport"),
                "minutes": round(a.get("minutes", 0)), "distance_km": a.get("distance_km"),
                "source": source,
            }
        log["activities"] = sorted(manual + list(existing.values()), key=lambda x: x.get("start") or "")
        store.save_log(log)
        touched.append(day)
    return touched


def merge_diet(items: list[dict], source: str = "fuel") -> list[str]:
    touched = []
    for it in items:
        d = date.fromisoformat(it["date"])
        log = store.load_log(d)
        log["diet"] = {k: v for k, v in it.items() if k != "date"} | {"source": source}
        store.save_log(log)
        touched.append(d.isoformat())
    return touched


def merge_burn(items: list[dict], source: str = "coros") -> list[str]:
    """Active calories per day. The total only grows during a day, so keep the highest."""
    touched = []
    for it in items:
        d = date.fromisoformat(it["date"])
        log = store.load_log(d)
        old = (log.get("burn") or {}).get("active_kcal") or 0
        log["burn"] = {"active_kcal": max(old, it["active_kcal"]), "source": source}
        store.save_log(log)
        touched.append(d.isoformat())
    return touched


def ingest_file(p: str | Path) -> list[str]:
    data = json.loads(Path(p).read_text(encoding="utf-8"))
    kind = data["kind"]
    items = data["items"]
    src = data.get("source")
    if kind == "sleep":
        return merge_sleep(items, src or "coros")
    if kind == "activities":
        return merge_activities(items, src or "strava")
    if kind == "diet":
        return merge_diet(items, src or "fuel")
    if kind == "burn":
        return merge_burn(items, src or "coros")
    if kind == "app_logs":
        from .appsync import merge_app_logs
        return merge_app_logs(items)
    if kind == "app_books":
        from .appsync import merge_app_books
        merge_app_books(items)
        return []
    raise ValueError(f"unknown kind: {kind}")


# ---- manual ticks -----------------------------------------------------------
def tick(d: date, habit_id: str, minutes: int | None = None, done: bool = True, note: str | None = None,
         book: str | None = None) -> dict:
    log = store.load_log(d)
    h = log.setdefault("habits", {})
    entry = h.get(habit_id, {})
    if minutes is not None:
        entry["minutes"] = (entry.get("minutes") or 0) + minutes
    entry["done"] = done
    if note:
        entry["note"] = note
    if book:
        entry["book"] = book
    h[habit_id] = entry
    store.save_log(log)
    return log


def session(d: date, habit_id: str, minutes: int, start: str | None = None, mood: str | None = None,
            note: str | None = None, book: str | None = None) -> dict:
    """Log one timed session (timer in the app): adds minutes and keeps the session with its note."""
    log = tick(d, habit_id, minutes=minutes, book=book)
    entry = log["habits"][habit_id]
    s = {"start": start, "minutes": minutes}
    if mood:
        s["mood"] = mood
    if note:
        s["note"] = note
    if book:
        s["book"] = book
    entry.setdefault("sessions", []).append(s)
    store.save_log(log)
    return log


def untick(d: date, habit_id: str) -> dict:
    log = store.load_log(d)
    (log.get("habits") or {}).pop(habit_id, None)
    store.save_log(log)
    return log


def reflect(d: date, when: str, answers: dict) -> dict:
    log = store.load_log(d)
    r = log.setdefault("reflection", {"morning": None, "evening": None, "checkpoints": []})
    if when == "checkpoint":
        r.setdefault("checkpoints", []).append(answers)
    else:
        r[when] = answers
    store.save_log(log)
    return log
