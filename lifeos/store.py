"""File-based storage. Everything is plain YAML/JSON in the repo so git is the history."""
from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(os.environ.get("LIFEOS_ROOT", Path(__file__).resolve().parent.parent))
TZ = ZoneInfo("Africa/Cairo")


def path(*parts: str) -> Path:
    return ROOT.joinpath(*parts)


def load_yaml(rel: str, default=None):
    p = path(rel)
    if not p.exists():
        return default
    with p.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or default


def save_yaml(rel: str, data) -> Path:
    p = path(rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True, width=100)
    return p


def profile() -> dict:
    return load_yaml("config/profile.yaml", {})


def habits_config() -> dict:
    return load_yaml("config/habits.yaml", {"core": [], "focus_pool": []})


def week_template() -> dict:
    return load_yaml("config/week_template.yaml", {})


def today() -> date:
    return datetime.now(TZ).date()


def parse_date(s: str | date | None) -> date:
    if s is None:
        return today()
    if isinstance(s, date):
        return s
    return date.fromisoformat(s)


# ---- weeks start on Sunday ------------------------------------------------
def week_start(d: date) -> date:
    # Python: Monday=0 .. Sunday=6
    return d - timedelta(days=(d.weekday() + 1) % 7)


def week_days(start: date) -> list[date]:
    return [start + timedelta(days=i) for i in range(7)]


DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def day_key(d: date) -> str:
    return DAY_KEYS[d.weekday()]


# ---- daily logs -------------------------------------------------------------
def empty_log(d: date) -> dict:
    return {
        "date": d.isoformat(),
        "sleep": None,
        "activities": [],
        "diet": None,
        "habits": {},
        "reflection": {"morning": None, "evening": None, "checkpoints": []},
        "rest_day": False,
    }


def log_path(d: date) -> str:
    return f"data/logs/{d.isoformat()}.json"


def load_log(d: date) -> dict:
    p = path(log_path(d))
    if not p.exists():
        return empty_log(d)
    with p.open(encoding="utf-8") as f:
        data = json.load(f)
    base = empty_log(d)
    base.update(data)
    return base


def save_log(log: dict) -> Path:
    p = path(log_path(date.fromisoformat(log["date"])))
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        json.dump(log, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return p


# ---- week plans -------------------------------------------------------------
def plan_path(start: date) -> str:
    return f"data/weeks/{start.isoformat()}.yaml"


def load_plan(start: date) -> dict | None:
    return load_yaml(plan_path(start))


def goals(year: int | None = None) -> dict:
    year = year or today().year
    g = load_yaml(f"goals/{year}.yaml")
    if g is None and year == 2026:  # Dec 2026: next year's plan is the live one
        g = load_yaml("goals/2027.yaml")
    return g or {"goals": []}


def books() -> list[dict]:
    return (load_yaml("data/books.yaml", {}) or {}).get("books", [])


def save_books(items: list[dict]) -> None:
    save_yaml("data/books.yaml", {"books": items})
