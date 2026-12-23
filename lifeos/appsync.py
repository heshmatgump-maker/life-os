"""Two-way sync between the repo and the Life OS artifact's database.

The artifact (a claude.ai page) stores:
  app/state        plan for this week, habit config, targets, goals, values   (repo -> app)
  books/<id>       one document per book                                    (both ways)
  logs/<date>      one document per day: habits, sessions, reflection,       (both ways)
                   rest_day, sleep, activities, diet, burn

`export_*` build documents to write with the artifact db tools; `merge_app_logs` and
`merge_app_books` fold what the app saved back into data/logs and data/books.yaml.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from . import habits, plan as planmod, store


def book_id(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "book"


def _jsonable(x):
    return json.loads(json.dumps(x, default=str))


def export_state(start: date | None = None) -> dict:
    start = start or store.week_start(store.today())
    prof, cfg, g = store.profile(), store.habits_config(), store.goals()
    plan = store.load_plan(start) or planmod.generate(start)
    goals = []
    for x in g.get("goals", []):
        goals.append({"id": x["id"], "area": x.get("area"), "title": x["title"], "why": x.get("why"),
                      "milestones": (x.get("milestones") or []) + (x.get("monthly") or [])})
    return _jsonable({
        "week_start": start.isoformat(),
        "plan": plan,
        "core": cfg["core"],
        "focus_pool": cfg["focus_pool"],
        "sleep": prof.get("sleep", {}),
        "marks": prof.get("marks", {}),
        "rest_kcal": habits.rest_kcal(prof.get("body", {}), store.today()),
        "nutrition": prof.get("nutrition", {}),
        "values": prof.get("values", []),
        "goals_status": g.get("status", "draft"),
        "vision": g.get("vision"),
        "goals": goals,
        "synced_at": store.today().isoformat(),
    })


def export_books() -> dict[str, dict]:
    return {book_id(b["title"]): _jsonable(b) for b in store.books()}


def export_logs(since: date, until: date | None = None) -> dict[str, dict]:
    until = until or store.today()
    out, d = {}, since
    while d <= until:
        lg = store.load_log(d)
        if any(lg.get(k) for k in ("habits", "sleep", "activities", "diet", "burn")) or lg.get("rest_day"):
            out[d.isoformat()] = _jsonable(lg)
        d += timedelta(days=1)
    return out


def _merge_sessions(a: list, b: list) -> list:
    seen, out = set(), []
    for s in (a or []) + (b or []):
        k = (s.get("start"), s.get("minutes"))
        if k not in seen:
            seen.add(k)
            out.append(s)
    return out


def merge_app_logs(items: list[dict]) -> list[str]:
    """Fold app log documents into data/logs. The app is the source of truth for manual habits
    and reflections; watch/food data keep the repo's value when the app has none."""
    days = []
    for doc in items:
        d = date.fromisoformat(doc["date"])
        log = store.load_log(d)
        for hid, e in (doc.get("habits") or {}).items():
            if e.get("done") is False and not e.get("minutes"):
                (log.get("habits") or {}).pop(hid, None)
                continue
            cur = log.setdefault("habits", {}).get(hid, {})
            merged = {**cur, **e}
            if cur.get("minutes") or e.get("minutes"):
                merged["minutes"] = max(cur.get("minutes") or 0, e.get("minutes") or 0)
            if cur.get("sessions") or e.get("sessions"):
                merged["sessions"] = _merge_sessions(cur.get("sessions"), e.get("sessions"))
            log["habits"][hid] = merged
        for hid in doc.get("removed") or []:
            (log.get("habits") or {}).pop(hid, None)
        r = doc.get("reflection") or {}
        lr = log.setdefault("reflection", {"morning": None, "evening": None, "checkpoints": []})
        for k in ("morning", "evening"):
            if r.get(k):
                lr[k] = r[k]
        cps = lr.get("checkpoints") or []
        for c in r.get("checkpoints") or []:
            if c not in cps:
                cps.append(c)
        lr["checkpoints"] = sorted(cps, key=lambda c: c.get("time") or "")
        if "rest_day" in doc:
            log["rest_day"] = bool(doc["rest_day"])
        for k in ("sleep", "diet"):
            if doc.get(k) and not log.get(k):
                log[k] = doc[k]
        if doc.get("activities") and not log.get("activities"):
            log["activities"] = doc["activities"]
        if doc.get("burn"):
            old = (log.get("burn") or {}).get("active_kcal") or 0
            if doc["burn"].get("active_kcal", 0) >= old:
                log["burn"] = doc["burn"]
        store.save_log(log)
        days.append(d.isoformat())
    return days


def merge_app_books(items: list[dict]) -> int:
    books = store.books()
    by_id = {book_id(b["title"]): b for b in books}
    for doc in items:
        bid = book_id(doc["title"])
        if doc.get("status") == "removed":
            if bid in by_id:
                books.remove(by_id.pop(bid))
            continue
        if bid in by_id:
            b = by_id[bid]
            b["status"] = doc.get("status", b.get("status"))
            notes = b.get("notes") or []
            for n in doc.get("notes") or []:
                if n not in notes:
                    notes.append(n)
            if notes:
                b["notes"] = notes
            for k in ("started", "finished"):
                if doc.get(k):
                    b[k] = doc[k]
            if doc.get("verify") is False:
                b.pop("verify", None)
        else:
            books.append({k: v for k, v in doc.items() if k in ("title", "status", "format", "notes", "started", "finished")})
    store.save_books(books)
    return len(items)
