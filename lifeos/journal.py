"""Weekly journal export: what they wrote in the app, as Markdown for the running journal doc.

The app keeps reflections, checkpoints, session notes and phone drift in `logs/<date>`.
`lifeos journal --week <sunday>` turns one week of that into a section that the Saturday
review adds to the journal log (and to the Google Doc on their Drive).
"""
from __future__ import annotations

from datetime import date

from . import store


def _clean(s) -> str:
    return " ".join(str(s or "").split())


def day_entries(log: dict) -> list[str]:
    """Bullet lines for one day, in the order the day happened. Empty when nothing was written."""
    out: list[str] = []
    refl = log.get("reflection") or {}

    m = refl.get("morning") or {}
    if m.get("feel"):
        out.append(f"- Morning, how I feel: {_clean(m['feel'])}")
    top3 = [_clean(t) for t in m.get("top3") or [] if _clean(t)]
    if top3:
        out.append("- Top 3: " + "; ".join(top3))
    if m.get("next"):
        out.append(f"- Next action: {_clean(m['next'])}")

    for c in sorted(refl.get("checkpoints") or [], key=lambda c: c.get("time") or ""):
        if c.get("feel"):
            at = f" {c['time']}" if c.get("time") else ""
            out.append(f"- Check-in{at}: {_clean(c['feel'])}")

    sessions = []
    for hid, h in (log.get("habits") or {}).items():
        for s in (h or {}).get("sessions") or []:
            if s.get("note"):
                sessions.append((s.get("start") or "", hid, s))
    for start, hid, s in sorted(sessions):
        what = s.get("book") or hid.replace("_", " ")
        mood = f", felt {s['mood'].lower()}" if s.get("mood") else ""
        out.append(f"- Note from {what} ({hid}{mood}): {_clean(s['note'])}")

    for d in log.get("drift") or []:
        bits = [f"{d['minutes']} min" if d.get("minutes") else None,
                f"at {d['time']}" if d.get("time") else None,
                f"started by: {_clean(d['cue'])}" if d.get("cue") else None]
        out.append("- Phone drift: " + ", ".join(b for b in bits if b))

    e = refl.get("evening") or {}
    for key, label in (("felt", "Evening, what I felt"), ("where", "Where in my body"),
                       ("needed", "What I needed"), ("action", "One small action")):
        if e.get(key):
            out.append(f"- {label}: {_clean(e[key])}")
    return out


def week_markdown(start: date) -> str:
    start = store.week_start(start)
    lines = [f"### From the app, week of {start:%-d %b %Y}", ""]
    any_day = False
    for d in store.week_days(start):
        entries = day_entries(store.load_log(d))
        if entries:
            any_day = True
            lines += [f"**{d:%A %-d %b}**", *entries, ""]
    if not any_day:
        lines += ["Nothing written in the app this week.", ""]
    return "\n".join(lines).rstrip() + "\n"
