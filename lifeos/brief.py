"""Morning brief and evening check-in text (sent by email from a scheduled Claude run)."""
from __future__ import annotations

from datetime import date, timedelta

from . import habits, plan as planmod, store


def _plan_for(d: date) -> dict:
    start = store.week_start(d)
    return store.load_plan(start) or planmod.generate(start)


def _book_note(d: date) -> str | None:
    notes = [(b["title"], n) for b in store.books() for n in (b.get("notes") or [])]
    if not notes:
        return None
    title, note = notes[d.toordinal() % len(notes)]
    return f"{note} ({title})"


def morning(d: date | None = None) -> str:
    d = d or store.today()
    prof = store.profile()
    p = _plan_for(d)
    day = (p.get("days") or {}).get(store.day_key(d), {})
    values = prof.get("values", [])
    value = values[d.toordinal() % len(values)] if values else ""
    week_logs = [store.load_log(x) for x in store.week_days(store.week_start(d)) if x < d]
    pool = {h["id"]: h for h in store.habits_config().get("focus_pool", [])}
    lines = [f"Good morning. {d.strftime('%A %d %b')}", ""]
    lines.append(f"Today: {day.get('train', '-')} | work: {day.get('work', '-')}")
    if day.get("note"):
        lines.append(f"Note: {day['note']}")
    lines.append(f"Wake target this week {p.get('wake_target')}, in bed by {p.get('bed_by')}.")
    lines += ["", "Core 5: sleep, training, meditation 10, reading 20, diet."]
    for f in p.get("focus", []):
        h = pool.get(f["id"], f)
        done = sum(habits.focus_amount(lg, h) for lg in week_logs)
        lines.append(f"Focus: {f['name']}: {done:g}/{f['weekly_target']} {f['unit']} so far")
    due = [m for m in p.get("milestones", []) if not m.get("overdue")][:2]
    for m in due:
        lines.append(f"Milestone: {m['title']} (due {m['due']})")
    lines += ["", f"Value of the day: {value}"]
    note = _book_note(d)
    if note:
        lines.append(f"From your books: {note}")
    lines += ["", "Morning reflection (app or tell Claude): how you feel, your Top 3, your next action."]
    return "\n".join(lines)


def evening(d: date | None = None) -> str:
    d = d or store.today()
    p = _plan_for(d)
    log = store.load_log(d)
    st = habits.core_status(log, p)
    done = [k for k, v in st.items() if v]
    open_ = [k for k, v in st.items() if not v]
    tomorrow = (p.get("days") or {}).get(store.day_key(d + timedelta(days=1)), {})
    lines = [f"Evening check-in. {d.strftime('%A %d %b')}", ""]
    lines.append(f"Done: {', '.join(done) or 'nothing logged yet'}")
    if open_:
        lines.append(f"Still open: {', '.join(open_)}. A 2-minute version still counts.")
    lines += ["", f"Tomorrow: {tomorrow.get('train', '-')}. Prep the bag and clothes now.",
              "3-2-1: screens off by 21:00, in bed by " + str(p.get("bed_by", "22:00")) + ".", "",
              "Reflect: what I felt, where in my body, what I needed, one small action."]
    return "\n".join(lines)
