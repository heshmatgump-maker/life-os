"""lifeos command line.

  lifeos tick reading --min 25 [--date 2026-12-15] [--book "Man's Search for Meaning"]
  lifeos tick room
  lifeos untick room
  lifeos rest                      # mark today a planned rest day
  lifeos reflect morning --feel "calm" --top3 "a;b;c" --next "swim"
  lifeos reflect evening --felt "..." --where "shoulders" --needed "..." --action "..."
  lifeos ingest data/inbox/sleep.json
  lifeos today                     # status of today's core + focus
  lifeos plan [--week 2026-12-20] [--save]
  lifeos review [--week 2026-12-13]
  lifeos brief morning|evening
  lifeos book add|status|note ...
  lifeos journal [--week 2026-12-20]  # the week's app notes as Markdown for the journal log
  lifeos app-export [--books] [--logs-since 2026-12-01]   # db_write ops for the artifact
"""
from __future__ import annotations

import argparse
import json
import sys

from . import brief, habits, ingest, plan as planmod, review, store


def _d(args):
    return store.parse_date(getattr(args, "date", None))


def cmd_tick(a):
    ingest.tick(_d(a), a.habit, minutes=a.min, note=a.note, book=a.book)
    print(f"ticked {a.habit} on {_d(a)}")


def cmd_untick(a):
    ingest.untick(_d(a), a.habit)
    print(f"removed {a.habit} on {_d(a)}")


def cmd_rest(a):
    log = store.load_log(_d(a))
    log["rest_day"] = True
    store.save_log(log)
    print(f"rest day: {_d(a)}")


def cmd_reflect(a):
    if a.when == "morning":
        ans = {"feel": a.feel, "top3": [t.strip() for t in (a.top3 or "").split(";") if t.strip()], "next": a.next}
    elif a.when == "evening":
        ans = {"felt": a.felt, "where": a.where, "needed": a.needed, "action": a.action}
    else:
        ans = {"time": a.time, "feel": a.feel}
    ans = {k: v for k, v in ans.items() if v}
    ingest.reflect(_d(a), a.when, ans)
    print(f"saved {a.when} reflection for {_d(a)}")


def cmd_app_export(a):
    """Print the documents to write into the Life OS artifact database as db_write ops."""
    from . import appsync
    ops = [{"op": "set", "path": "app/state", "data": appsync.export_state(store.parse_date(a.week) if a.week else None)}]
    if a.books:
        ops += [{"op": "set", "path": f"books/{k}", "data": v} for k, v in appsync.export_books().items()]
    if a.logs_since:
        ops += [{"op": "merge", "path": f"logs/{k}", "data": v}
                for k, v in appsync.export_logs(store.parse_date(a.logs_since)).items()]
    print(json.dumps(ops, ensure_ascii=False))


def cmd_ingest(a):
    for f in a.files:
        days = ingest.ingest_file(f)
        print(f"{f}: {len(days)} days updated")


def cmd_today(a):
    d = _d(a)
    p = store.load_plan(store.week_start(d))
    st = habits.core_status(store.load_log(d), p)
    for k, v in st.items():
        print(f"{review.MARK[v]} {k}")


def cmd_plan(a):
    p = planmod.generate(store.parse_date(a.week))
    if a.save:
        print("saved", planmod.save(p))
    else:
        print(json.dumps(p, indent=2, ensure_ascii=False))


def cmd_review(a):
    print(review.write_week(store.parse_date(a.week)))


def cmd_brief(a):
    print(brief.morning(_d(a)) if a.kind == "morning" else brief.evening(_d(a)))


def cmd_book(a):
    items = store.books()
    match = [b for b in items if b["title"].lower() == (a.title or "").lower()]
    if a.action == "add":
        if match:
            sys.exit("already on the list")
        items.append({"title": a.title, "status": a.status or "queued", "format": a.format or "read"})
    elif not match:
        sys.exit(f"not found: {a.title}")
    elif a.action == "status":
        match[0]["status"] = a.status
        if a.status in ("reading", "listening"):
            match[0].setdefault("started", str(store.today()))
        if a.status == "finished":
            match[0]["finished"] = str(store.today())
    elif a.action == "note":
        match[0].setdefault("notes", []).append(a.text)
    store.save_books(items)
    print("books updated")


def cmd_journal(a):
    from . import journal
    d = store.parse_date(a.week) if a.week else store.week_start(store.today())
    print(journal.week_markdown(d), end="")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lifeos")
    sub = ap.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("tick"); t.add_argument("habit"); t.add_argument("--min", type=int)
    t.add_argument("--note"); t.add_argument("--book"); t.add_argument("--date"); t.set_defaults(f=cmd_tick)
    u = sub.add_parser("untick"); u.add_argument("habit"); u.add_argument("--date"); u.set_defaults(f=cmd_untick)
    r = sub.add_parser("rest"); r.add_argument("--date"); r.set_defaults(f=cmd_rest)

    rf = sub.add_parser("reflect"); rf.add_argument("when", choices=["morning", "evening", "checkpoint"])
    for opt in ("feel", "top3", "next", "felt", "where", "needed", "action", "time", "date"):
        rf.add_argument(f"--{opt}")
    rf.set_defaults(f=cmd_reflect)

    i = sub.add_parser("ingest"); i.add_argument("files", nargs="+"); i.set_defaults(f=cmd_ingest)
    td = sub.add_parser("today"); td.add_argument("--date"); td.set_defaults(f=cmd_today)
    p = sub.add_parser("plan"); p.add_argument("--week"); p.add_argument("--save", action="store_true")
    p.set_defaults(f=cmd_plan)
    rv = sub.add_parser("review"); rv.add_argument("--week"); rv.set_defaults(f=cmd_review)
    b = sub.add_parser("brief"); b.add_argument("kind", choices=["morning", "evening"]); b.add_argument("--date")
    b.set_defaults(f=cmd_brief)
    ae = sub.add_parser("app-export"); ae.add_argument("--week"); ae.add_argument("--books", action="store_true")
    ae.add_argument("--logs-since"); ae.set_defaults(f=cmd_app_export)
    jn = sub.add_parser("journal"); jn.add_argument("--week"); jn.set_defaults(f=cmd_journal)
    bk = sub.add_parser("book"); bk.add_argument("action", choices=["add", "status", "note"])
    bk.add_argument("title"); bk.add_argument("--status"); bk.add_argument("--format"); bk.add_argument("--text")
    bk.set_defaults(f=cmd_book)

    a = ap.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
