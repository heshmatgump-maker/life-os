"""Auto-generate the weekly plan (Sunday to Saturday)."""
from __future__ import annotations

from datetime import date, timedelta

from . import habits, store


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def next_wake_target(prev_plan: dict | None, prev_logs: list[dict], prof: dict) -> tuple[str, str]:
    """Step the wake target 15 min earlier after a week with 5+ on-target wakes."""
    s = prof.get("sleep", {})
    goal = habits._minutes(s.get("wake_goal", "05:00"))
    current = habits._minutes((prev_plan or {}).get("wake_target") or s.get("wake_target", "06:00"))
    hits = sum(
        1 for lg in prev_logs
        if lg.get("sleep") and lg["sleep"].get("wake") and habits._minutes(lg["sleep"]["wake"]) <= current + 10
    )
    if hits >= 5 and current > goal:
        new = max(goal, current - s.get("wake_step_min", 15))
        return _hhmm(new), f"{hits}/7 on-target wakes last week, stepping to {_hhmm(new)}"
    return _hhmm(current), f"{hits}/7 on-target wakes last week, holding at {_hhmm(current)}"


def focus_completion(habit: dict, logs: list[dict], weeks: float) -> float:
    target = habit.get("weekly_target", 1) * weeks
    done = sum(habits.focus_amount(lg, habit) for lg in logs)
    return min(1.0, done / target) if target else 1.0


def pick_focus(pool: list[dict], logs_14d: list[dict], recent_plans: list[dict], n: int = 2) -> list[dict]:
    """Pinned first; then lowest 2-week completion, ties broken by priority.

    A focus habit naturally rotates out once it reaches ~80%+ completion, because
    something weaker will then rank below it. `recent_plans` is kept for future rules.
    """
    scored = []
    for h in pool:
        rate = focus_completion(h, logs_14d, 2)
        score = rate - 0.1 * h.get("priority", 1) - (10 if h.get("pinned") else 0)
        scored.append((score, h, rate))
    scored.sort(key=lambda x: x[0])
    return [{"id": h["id"], "name": h["name"], "unit": h["unit"], "weekly_target": h["weekly_target"],
             "last_2w_rate": round(rate, 2)} for _, h, rate in scored[:n]]


def milestones_due(g: dict, start: date, horizon_days: int = 60) -> list[dict]:
    end = start + timedelta(days=horizon_days)
    out = []
    for goal in g.get("goals", []):
        for m in (goal.get("monthly") or []) + (goal.get("milestones") or []):
            if m.get("status") in ("done", "dropped"):
                continue
            due = m["due"] if isinstance(m["due"], date) else date.fromisoformat(str(m["due"]))
            if due <= end:
                out.append({"goal": goal["id"], "id": m["id"], "title": m["title"], "due": due.isoformat(),
                            "overdue": due < start})
    return sorted(out, key=lambda x: x["due"])


def generate(start: date | None = None) -> dict:
    start = store.week_start(start or store.today())
    prof = store.profile()
    cfg = store.habits_config()
    prev_start = start - timedelta(days=7)
    prev_plan = store.load_plan(prev_start)
    prev_logs = [store.load_log(d) for d in store.week_days(prev_start)]
    logs_14d = [store.load_log(start - timedelta(days=i)) for i in range(1, 15)]
    recent_plans = [store.load_plan(start - timedelta(days=7 * k)) for k in (1, 2)]

    wake, wake_reason = next_wake_target(prev_plan, prev_logs, prof)
    focus = pick_focus(cfg.get("focus_pool", []), logs_14d, [p for p in recent_plans if p])
    tmpl = store.week_template()
    days = {}
    for d in store.week_days(start):
        k = store.day_key(d)
        days[k] = {"date": d.isoformat(), **(tmpl.get(k) or {})}

    plan = {
        "week_start": start.isoformat(),
        "wake_target": wake,
        "wake_reason": wake_reason,
        "bed_by": prof.get("sleep", {}).get("bed_by", "22:00"),
        "core": [h["id"] for h in cfg.get("core", [])],
        "focus": focus,
        "milestones": milestones_due(store.goals(start.year), start),
        "days": days,
        "coach_notes": "",  # filled by Claude at the Saturday review
    }
    return plan


def save(plan: dict) -> str:
    rel = store.plan_path(date.fromisoformat(plan["week_start"]))
    store.save_yaml(rel, plan)
    return rel
