"""Weekly / monthly review: numbers first, then Claude adds the coaching narrative."""
from __future__ import annotations

from collections import Counter
from datetime import date
from statistics import mean

from . import habits, store

MARK = {True: "✓", False: "✗", None: "·"}
LEVEL_MARK = {"full": "✓✓", "part": "✓", "miss": "✗", None: "·"}


def _avg_time(values: list[str], bed: bool = False) -> str | None:
    if not values:
        return None
    mins = [habits._bed_minutes(v) if bed else habits._minutes(v) for v in values]
    m = round(mean(mins)) % (24 * 60)
    return f"{m // 60:02d}:{m % 60:02d}"


def week_stats(start: date) -> dict:
    start = store.week_start(start)
    plan = store.load_plan(start) or {}
    logs = [store.load_log(d) for d in store.week_days(start)]
    cfg = store.habits_config()
    core_ids = [h["id"] for h in cfg.get("core", [])]

    grid = {lg["date"]: habits.core_status(lg, plan) for lg in logs}
    levels = {lg["date"]: habits.core_levels(lg, plan) for lg in logs}
    core_rate = {}
    for hid in core_ids:
        vals = [grid[d][hid] for d in grid]
        known = [v for v in vals if v is not None]
        core_rate[hid] = {"done": sum(1 for v in known if v), "logged": len(known)}

    # never miss twice. Auto habits (watch / food log): no data counts as a miss.
    # Manual habits: no tick means "not logged", reported separately.
    auto = {h["id"] for h in cfg.get("core", []) if h.get("source") != "manual"}
    missed_twice, unlogged = [], []
    days = [d for d in sorted(grid) if d < store.today().isoformat()]
    for hid in core_ids:
        if hid not in auto and all(grid[d][hid] is None for d in days):
            unlogged.append(hid)
            continue
        for a, b in zip(days, days[1:]):
            miss = lambda v: v is False or (v is None and hid in auto)
            if miss(grid[a][hid]) and miss(grid[b][hid]):
                missed_twice.append(hid)
                break

    focus = []
    pool = {h["id"]: h for h in cfg.get("focus_pool", [])}
    for f in plan.get("focus", []):
        h = pool.get(f["id"], f)
        done = sum(habits.focus_amount(lg, h) for lg in logs)
        focus.append({"id": f["id"], "name": f.get("name", f["id"]), "done": done,
                      "target": f["weekly_target"], "unit": f["unit"],
                      "slipped": sum(1 for lg in logs if habits.habit_value(lg, f["id"]).get("slipped"))})

    sleeps = [lg["sleep"] for lg in logs if lg.get("sleep")]
    acts = [a for lg in logs for a in lg.get("activities", [])]
    by_sport: dict[str, int] = {}
    for a in acts:
        by_sport[a.get("sport", "?")] = by_sport.get(a.get("sport", "?"), 0) + a.get("minutes", 0)
    diets = [lg["diet"] for lg in logs if lg.get("diet")]
    reading_min = sum(habits.habit_value(lg, "reading").get("minutes") or 0 for lg in logs)
    listening_min = sum(habits.habit_value(lg, "listening").get("minutes") or 0 for lg in logs)
    reflections = sum(1 for lg in logs if (lg.get("reflection") or {}).get("morning")
                      or (lg.get("reflection") or {}).get("evening"))

    session_notes = []
    for lg in logs:
        for hid, e in (lg.get("habits") or {}).items():
            for ss in e.get("sessions") or []:
                if ss.get("note") or ss.get("mood"):
                    session_notes.append({"date": lg["date"], "habit": hid, "minutes": ss.get("minutes"),
                                          "mood": ss.get("mood"), "note": ss.get("note")})

    return {
        "week_start": start.isoformat(),
        "wake_target": plan.get("wake_target") or store.profile().get("sleep", {}).get("wake_target"),
        "grid": grid,
        "levels": levels,
        "core_rate": core_rate,
        "missed_twice": missed_twice,
        "unlogged": unlogged,
        "focus": focus,
        "sleep": {
            "nights": len(sleeps),
            "avg_wake": _avg_time([s["wake"] for s in sleeps if s.get("wake")]),
            "avg_bed": _avg_time([s["bed"] for s in sleeps if s.get("bed")], bed=True),
            "avg_asleep_h": round(mean([s["asleep_min"] for s in sleeps if s.get("asleep_min")]) / 60, 1)
            if any(s.get("asleep_min") for s in sleeps) else None,
            "avg_score": round(mean([s["score"] for s in sleeps if s.get("score")]))
            if any(s.get("score") for s in sleeps) else None,
        },
        "leaks": time_leaks(logs),
        "training": {"sessions": len(acts), "minutes_by_sport": by_sport},
        "diet": {
            "days_logged": len(diets),
            "avg_kcal": round(mean([d["kcal"] for d in diets if d.get("kcal")])) if diets else None,
            "avg_protein_g": round(mean([d.get("protein_g") or 0 for d in diets])) if diets else None,
        },
        "reading_min": reading_min,
        "listening_min": listening_min,
        "reflection_days": reflections,
        "session_notes": session_notes,
        "milestones": plan.get("milestones", []),
    }


def _gap(start: str | None, end: str | None) -> int | None:
    """Minutes from one clock time to the next; same limits as gap() in the app."""
    if not start or not end:
        return None
    (h1, m1), (h2, m2) = (map(int, t.split(":")[:2]) for t in (start, end))
    g = (h2 * 60 + m2 - h1 * 60 - m1) % 1440
    return g if g <= 300 else 0 if g >= 1410 else None


def time_leaks(logs: list[dict]) -> dict:
    """Phone drift and time awake in bed. `bed` sits on the wake-up day, like the watch's sleep."""
    drifts = [x for lg in logs for x in lg.get("drift") or []]
    beds = [(lg.get("bed") or {}, lg.get("sleep") or {}) for lg in logs]
    settle = [g for b, s in beds if (g := _gap(b.get("in"), s.get("bed"))) is not None]
    lie = [g for b, s in beds if (g := _gap(s.get("wake"), b.get("out"))) is not None]
    return {
        "drift_min": sum(x.get("minutes") or 0 for x in drifts),
        "drift_count": len(drifts),
        "drift_days": sum(1 for lg in logs if lg.get("drift")),
        "cues": Counter(x["cue"] for x in drifts if x.get("cue")).most_common(),
        "times": sorted(x["time"] for x in drifts if x.get("time")),
        "avg_settle_min": round(mean(settle)) if settle else None,
        "avg_lie_in_min": round(mean(lie)) if lie else None,
    }


def area_scores(s: dict) -> dict[str, int]:
    """0-10 per area, same areas as the month-plan 'Week conclusion'. Claude may adjust."""
    def rate(hid):
        r = s["core_rate"].get(hid, {"done": 0})
        return round(10 * r["done"] / 7)
    scores = {"Sleep": rate("sleep"), "Sport": rate("training"), "Meditation": rate("meditation"),
              "Reading": rate("reading"), "Diet": rate("diet")}
    for f in s["focus"]:
        scores[f["name"]] = round(10 * min(1, f["done"] / f["target"])) if f["target"] else 0
    return scores


def render_markdown(s: dict) -> str:
    days = sorted(s["grid"])
    core_ids = list(next(iter(s["grid"].values())).keys()) if s["grid"] else []
    labels = [date.fromisoformat(d).strftime("%a") for d in days]
    lines = [f"# Week review: {s['week_start']}", ""]
    lines += ["## Core habits", "", "| Habit | " + " | ".join(labels) + " | Done |",
              "|---|" + "---|" * len(days) + "---|"]
    for hid in core_ids:
        row = [LEVEL_MARK[s["levels"][d][hid]] for d in days]
        r = s["core_rate"][hid]
        lines.append(f"| {hid} | " + " | ".join(row) + f" | {r['done']}/7 |")
    lines += ["", "✓✓ fully done, ✓ partly done, ✗ missed, · no data", ""]
    if s["missed_twice"]:
        lines.append(f"**Missed twice in a row:** {', '.join(s['missed_twice'])}. Plan a 2-minute version.")
        lines.append("")
    if s.get("unlogged"):
        lines.append(f"**Not logged this week:** {', '.join(s['unlogged'])}. Tick them in the app or tell Claude.")
        lines.append("")
    if s["focus"]:
        lines += ["## Focus habits", ""]
        for f in s["focus"]:
            lines.append(f"- {f['name']}: {f['done']:g} / {f['target']} {f['unit']}"
                         + (f", slipped on {f['slipped']}" if f.get("slipped") else ""))
        lines.append("")
    sl = s["sleep"]
    lines += ["## Sleep", "",
              f"- Wake target {s.get('wake_target') or '-'}; average wake {sl['avg_wake'] or '-'}, "
              f"bed {sl['avg_bed'] or '-'}, asleep {sl['avg_asleep_h'] or '-'} h, score {sl['avg_score'] or '-'} "
              f"({sl['nights']} nights)", ""]
    lk = s["leaks"]
    if lk["drift_count"] or lk["avg_settle_min"] is not None or lk["avg_lie_in_min"] is not None:
        def mins(v):
            return "-" if v is None else f"{v} min"
        lines += ["## Where time went", "",
                  f"- Phone drift: {lk['drift_min']} min in {lk['drift_count']} times over {lk['drift_days']} days",
                  f"- Awake in bed: {mins(lk['avg_settle_min'])} to fall asleep, "
                  f"{mins(lk['avg_lie_in_min'])} after waking (averages)"]
        if lk["cues"]:
            lines.append("- Started by: " + ", ".join(f"{c} ({n})" for c, n in lk["cues"]))
        if lk["times"]:
            lines.append("- Logged at: " + ", ".join(lk["times"]))
        lines.append("")
    tr = s["training"]
    sports = ", ".join(f"{k} {v} min" for k, v in tr["minutes_by_sport"].items()) or "none logged"
    lines += ["## Training", "", f"- {tr['sessions']} sessions: {sports}", ""]
    dt = s["diet"]
    lines += ["## Nutrition", "",
              f"- {dt['days_logged']} days logged; avg {dt['avg_kcal'] or '-'} kcal, {dt['avg_protein_g'] or '-'} g protein", ""]
    lines += ["## Learning and reflection", "",
              f"- Reading {s['reading_min']} min, listening {s['listening_min']} min, reflections on {s['reflection_days']} days", ""]
    if s.get("session_notes"):
        lines += ["Session notes:", ""]
        for n in s["session_notes"]:
            bits = ", ".join(x for x in (n.get("mood"), n.get("note")) if x)
            lines.append(f"- {n['date'][5:]} {n['habit']} {n['minutes']} min: {bits}")
        lines.append("")
    if s["milestones"]:
        lines += ["## Milestones in view", ""]
        for m in s["milestones"]:
            flag = " (overdue)" if m.get("overdue") else ""
            lines.append(f"- [{m['goal']}] {m['title']}, due {m['due']}{flag}")
        lines.append("")
    lines += ["## Scores (0-10)", ""]
    lines += [f"- {k}: {v}" for k, v in area_scores(s).items()]
    lines += ["", "## Coach notes", "", "_Claude: wins, patterns, journal insights, one change for next week._", ""]
    return "\n".join(lines)


def write_week(start: date) -> str:
    s = week_stats(start)
    rel = f"reviews/{s['week_start']}.md"
    p = store.path(rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(render_markdown(s), encoding="utf-8")
    return rel

