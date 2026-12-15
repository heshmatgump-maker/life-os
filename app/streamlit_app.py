"""One-tap checklist, reflections, week view, books and milestones.

Run locally:   streamlit run app/streamlit_app.py
On the phone:  deploy to Streamlit Community Cloud (see README). With the secret
               LIFEOS_GIT_PUSH=1 and a GitHub token, every save is committed and pushed,
               so Claude sees it in the repo.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lifeos import habits, ingest, plan as planmod, review, store  # noqa: E402
sys.path.insert(0, str(ROOT / "app"))
from timer import session_timer  # noqa: E402

st.set_page_config(page_title="Life OS", page_icon="✓", layout="centered")


# ---- optional git sync (for the hosted app) ---------------------------------
def _secret(name: str) -> str | None:
    try:
        return st.secrets.get(name) or os.environ.get(name)
    except Exception:
        return os.environ.get(name)


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=False, capture_output=True, text=True)


def _sync_on() -> bool:
    return _secret("LIFEOS_GIT_PUSH") == "1"


def _auth_remote() -> None:
    token, repo = _secret("GITHUB_TOKEN"), _secret("LIFEOS_REPO")
    if token and repo:
        git("remote", "set-url", "origin", f"https://x-access-token:{token}@github.com/{repo}.git")
    git("config", "user.name", "life-os app")
    git("config", "user.email", "life-os@users.noreply.github.com")


def sync_pull() -> None:
    if _sync_on() and "pulled" not in st.session_state:
        _auth_remote()
        git("pull", "--rebase", "--autostash", "origin", "main")
        st.session_state.pulled = True


def sync_push(msg: str) -> None:
    if not _sync_on():
        return
    _auth_remote()
    git("add", "data")
    git("commit", "-m", msg)
    git("pull", "--rebase", "--autostash", "origin", "main")
    r = git("push", "origin", "HEAD:main")
    if r.returncode == 0:
        st.toast("Saved ✓")
    else:
        st.toast("Saved on this device, but not synced to GitHub. Check the token in Secrets.")


sync_pull()
if "toast" in st.session_state:
    st.toast(st.session_state.pop("toast"))

# ---- header -----------------------------------------------------------------
d = st.date_input("Day", value=store.today(), max_value=store.today())
start = store.week_start(d)
plan = store.load_plan(start) or planmod.generate(start)
log = store.load_log(d)
cfg = store.habits_config()
prof = store.profile()
status = habits.core_status(log, plan)
day = (plan.get("days") or {}).get(store.day_key(d), {})

st.markdown(f"### {d.strftime('%A %d %b')}")
st.caption(f"{day.get('train', '')} · work: {day.get('work', '-')} · wake {plan.get('wake_target')} · bed {plan.get('bed_by')}")

tab_today, tab_timer, tab_reflect, tab_week, tab_books, tab_goals = st.tabs(
    ["Today", "Timer", "Reflect", "Week", "Books", "Goals"])

# ---- quick thought (pinned at the bottom of every tab) ----------------------
thought = st.chat_input("Jot a thought or feeling…")
if thought:
    from datetime import datetime
    now = datetime.now(store.TZ)
    ingest.reflect(now.date(), "checkpoint", {"time": now.strftime("%H:%M"), "feel": thought})
    sync_push(f"note {now.date()}")
    st.toast("Noted ✓")

# ---- timer ------------------------------------------------------------------
with tab_timer:
    from datetime import datetime
    all_books = store.books()
    read_book = next((b["title"] for b in all_books if b.get("status") == "reading"), None)
    listen_book = next((b["title"] for b in all_books if b.get("status") == "listening"), None)
    tlog = store.load_log(store.today())
    today_min = {h: habits.habit_value(tlog, h).get("minutes") or 0 for h in ("meditation", "reading", "listening")}
    done_session = session_timer(today_min, read_book, listen_book)
    if done_session and done_session.get("minutes"):
        started = datetime.fromtimestamp(done_session["start"] / 1000, store.TZ)
        hid = done_session["habit"]
        book = read_book if hid == "reading" else listen_book if hid == "listening" else None
        note = (done_session.get("note") or "").strip() or None
        ingest.session(started.date(), hid, int(done_session["minutes"]), start=started.strftime("%H:%M"),
                       mood=done_session.get("mood"), note=note, book=book)
        if note and book:
            for b in all_books:
                if b["title"] == book:
                    b.setdefault("notes", []).append(note)
            store.save_books(all_books)
        sync_push(f"{hid} session {done_session['minutes']} min {started.date()}")
        st.session_state.toast = f"{done_session['minutes']} min saved ✓"
        st.rerun()
    st.caption("Bells play through your phone speaker, so turn the volume up. The screen stays on while the timer runs.")

# ---- today ------------------------------------------------------------------
with tab_today:
    st.subheader("Core 5")
    auto_note = {"sleep": "from COROS", "training": "from Strava/COROS", "diet": "from Fuel & Body"}
    for h in cfg["core"]:
        hid = h["id"]
        mark = review.MARK[status[hid]]
        if h.get("source") != "manual":
            extra = ""
            if hid == "sleep" and log.get("sleep"):
                s = log["sleep"]
                extra = f" — bed {s.get('bed')}, up {s.get('wake')}, score {s.get('score')}"
            if hid == "diet" and log.get("diet"):
                extra = f" — {log['diet'].get('kcal')} kcal, {log['diet'].get('protein_g')} g protein"
            if hid == "training" and log.get("activities"):
                extra = " — " + ", ".join(f"{a['sport']} {a['minutes']}m" for a in log["activities"])
            st.write(f"{mark} **{h['name']}** ({auto_note.get(hid)}){extra}")
        else:
            cur = habits.habit_value(log, hid).get("minutes") or 0
            c1, c2 = st.columns([3, 2])
            c1.write(f"{mark} **{h['name']}** · {cur} min")
            add = c2.selectbox("add", [0, 5, 10, 15, 20, 30, 45, 60], key=f"add_{hid}", label_visibility="collapsed")
            if add and c2.button("Add", key=f"btn_{hid}"):
                book = None
                if hid == "reading":
                    reading = [b["title"] for b in store.books() if b.get("status") in ("reading", "listening")]
                    book = reading[0] if reading else None
                ingest.tick(d, hid, minutes=add, book=book)
                sync_push(f"tick {hid} {d}")
                st.rerun()

    rest = st.toggle("Planned rest day", value=bool(log.get("rest_day")))
    if rest != bool(log.get("rest_day")):
        log["rest_day"] = rest
        store.save_log(log)
        sync_push(f"rest {d}")
        st.rerun()

    st.subheader("This week's focus")
    pool = {h["id"]: h for h in cfg["focus_pool"]}
    week_logs = [store.load_log(x) for x in store.week_days(start)]
    for f in plan.get("focus", []):
        h = pool.get(f["id"], f)
        done = sum(habits.focus_amount(lg, h) for lg in week_logs)
        st.progress(min(1.0, done / f["weekly_target"]), text=f"{f['name']}: {done:g}/{f['weekly_target']} {f['unit']}")
        if h.get("unit") == "minutes":
            add = st.selectbox("minutes", [0, 10, 15, 20, 30, 45, 60, 90], key=f"f_{f['id']}")
            if add and st.button(f"Log {f['name']}", key=f"fb_{f['id']}"):
                ingest.tick(d, f["id"], minutes=add)
                sync_push(f"tick {f['id']} {d}")
                st.rerun()
        else:
            done_today = bool(habits.habit_value(log, f["id"]))
            if st.checkbox(f"Done today: {f['name']}", value=done_today, key=f"fc_{f['id']}") != done_today:
                (ingest.untick if done_today else ingest.tick)(d, f["id"])
                sync_push(f"tick {f['id']} {d}")
                st.rerun()

    with st.expander("Other habits (not this week's focus)"):
        focus_ids = {f["id"] for f in plan.get("focus", [])}
        for h in cfg["focus_pool"]:
            if h["id"] in focus_ids:
                continue
            on = bool(habits.habit_value(log, h["id"]))
            if st.checkbox(h["name"], value=on, key=f"o_{h['id']}") != on:
                (ingest.untick if on else ingest.tick)(d, h["id"])
                sync_push(f"tick {h['id']} {d}")
                st.rerun()

# ---- reflect ----------------------------------------------------------------
with tab_reflect:
    r = log.get("reflection") or {}
    with st.form("morning"):
        st.subheader("Morning")
        m = r.get("morning") or {}
        feel = st.text_input("How do I feel?", m.get("feel", ""))
        top3 = st.text_area("Top 3 (one per line)", "\n".join(m.get("top3", [])))
        nxt = st.text_input("Next action", m.get("next", ""))
        if st.form_submit_button("Save morning"):
            ingest.reflect(d, "morning", {"feel": feel, "top3": [t for t in top3.splitlines() if t.strip()], "next": nxt})
            sync_push(f"morning reflection {d}")
            st.success("Saved")
    with st.form("checkpoint", clear_on_submit=True):
        st.subheader("4-hour check")
        feel = st.text_input("Right now I feel…")
        if st.form_submit_button("Save check") and feel:
            from datetime import datetime
            ingest.reflect(d, "checkpoint", {"time": datetime.now(store.TZ).strftime("%H:%M"), "feel": feel})
            sync_push(f"checkpoint {d}")
            st.success("Saved")
    for c in r.get("checkpoints", []):
        st.caption(f"{c.get('time')}: {c.get('feel')}")
    with st.form("evening"):
        st.subheader("Evening")
        e = r.get("evening") or {}
        felt = st.text_input("What I felt", e.get("felt", ""))
        where = st.text_input("Where in my body", e.get("where", ""))
        needed = st.text_input("What I needed", e.get("needed", ""))
        action = st.text_input("One small action", e.get("action", ""))
        if st.form_submit_button("Save evening"):
            ingest.reflect(d, "evening", {"felt": felt, "where": where, "needed": needed, "action": action})
            sync_push(f"evening reflection {d}")
            st.success("Saved")

# ---- week -------------------------------------------------------------------
with tab_week:
    s = review.week_stats(start)
    st.markdown(review.render_markdown(s).split("## Coach notes")[0])
    if plan.get("coach_notes"):
        st.info(plan["coach_notes"])
    if st.button("Previous week review"):
        st.markdown(review.render_markdown(review.week_stats(start - timedelta(days=7))))

# ---- books ------------------------------------------------------------------
with tab_books:
    items = store.books()
    active = [b for b in items if b.get("status") in ("reading", "listening")]
    for b in active:
        with st.expander(f"{'🎧' if b.get('format') == 'audio' else '📖'} {b['title']}", expanded=True):
            for n in b.get("notes") or []:
                st.write(f"- {n}")
            note = st.text_input("Add a key note", key=f"n_{b['title']}")
            c1, c2 = st.columns(2)
            if c1.button("Save note", key=f"sn_{b['title']}") and note:
                b.setdefault("notes", []).append(note)
                store.save_books(items)
                sync_push(f"book note: {b['title']}")
                st.rerun()
            if c2.button("Finished ✓", key=f"fin_{b['title']}"):
                b["status"] = "finished"
                b["finished"] = str(store.today())
                store.save_books(items)
                sync_push(f"finished: {b['title']}")
                st.rerun()
    st.subheader("Start next")
    queued = [b["title"] for b in items if b.get("status") == "queued"]
    pick = st.selectbox("Queued", [""] + queued)
    fmt = st.radio("Format", ["read", "audio"], horizontal=True)
    if pick and st.button("Start"):
        for b in items:
            if b["title"] == pick:
                b["status"] = "listening" if fmt == "audio" else "reading"
                b["format"] = fmt
                b["started"] = str(store.today())
        store.save_books(items)
        sync_push(f"started: {pick}")
        st.rerun()
    st.caption(f"Finished: {sum(1 for b in items if b.get('status') == 'finished')} books")

# ---- goals ------------------------------------------------------------------
with tab_goals:
    g = store.goals(start.year)
    if g.get("status") == "draft":
        st.warning("2027 plan is a draft. Confirm dates at the Saturday review.")
    for goal in g.get("goals", []):
        with st.expander(f"{goal.get('area')}: {goal['title']}"):
            if goal.get("why"):
                st.caption(goal["why"])
            for m in (goal.get("milestones") or []) + (goal.get("monthly") or []):
                icon = {"done": "✅", "doing": "🔄", "dropped": "➖"}.get(m.get("status"), "⬜")
                st.write(f"{icon} {m['title']} · due {m['due']}")
