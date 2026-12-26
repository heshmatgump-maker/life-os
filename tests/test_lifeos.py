import json
import shutil
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture()
def lifeos(tmp_path, monkeypatch):
    for d in ("config", "goals"):
        shutil.copytree(REPO / d, tmp_path / d)
    (tmp_path / "data").mkdir()
    shutil.copy(REPO / "data/books.yaml", tmp_path / "data/books.yaml")
    from lifeos import store
    monkeypatch.setattr(store, "ROOT", tmp_path)
    monkeypatch.setattr(store, "today", lambda: date(2026, 12, 20))
    import lifeos
    return lifeos


def test_week_starts_sunday(lifeos):
    from lifeos import store
    assert store.week_start(date(2026, 12, 15)) == date(2026, 12, 13)  # Tue -> Sun
    assert store.week_start(date(2026, 12, 13)) == date(2026, 12, 13)
    assert store.week_start(date(2026, 12, 19)) == date(2026, 12, 13)  # Sat


@pytest.mark.parametrize("wake,bed,wake_lv,bed_lv,night", [
    ("04:50", "21:50", "full", "full", "full"),
    ("05:05", "22:14", "full", "full", "full"),
    ("05:06", "22:15", "part", "miss", "part"),
    ("05:30", "23:21", "part", "miss", "part"),
    ("05:31", "22:00", "miss", "full", "part"),
    ("08:40", "00:30", "miss", "miss", "miss"),
])
def test_sleep_levels(lifeos, wake, bed, wake_lv, bed_lv, night):
    from lifeos import habits, store
    m, s = store.profile()["marks"], {"wake": wake, "bed": bed}
    assert (habits.wake_level(s, m), habits.bed_level(s, m), habits.sleep_level(s, m)) == (wake_lv, bed_lv, night)
    assert habits.sleep_level(None, m) is None


@pytest.mark.parametrize("eaten,active,level", [
    (1800, 532, "full"), (1801, 532, "part"), (2300, 532, "part"), (2301, 532, "miss"),
    (380, 600, None), (1800, None, None), (None, 600, None),
])
def test_diet_level_is_burned_minus_eaten(lifeos, eaten, active, level):
    from lifeos import habits
    log = {"date": "2026-12-15", "diet": {"kcal": eaten}, "burn": {"active_kcal": active}}
    assert habits.diet_level(log, 1768, {}) == level
    assert habits.diet_level({**log, "date": "2026-12-20"}, 1768, {}) is None  # today: still running


def test_rest_kcal(lifeos):
    from lifeos import habits, store
    assert habits.rest_kcal(store.profile()["body"], date(2026, 12, 23)) == 1768


def test_reading_and_meditation_levels(lifeos):
    from lifeos.habits import minutes_level
    log = lambda m: {"habits": {"reading": {"minutes": m, "done": bool(m)}}}
    assert [minutes_level(log(m), "reading", 25) for m in (0, 5, 24, 25)] == [None, "part", "part", "full"]


def test_ingest_dedupes_double_recorded_activity(lifeos, tmp_path):
    from lifeos import ingest, store
    f = tmp_path / "a.json"
    f.write_text(json.dumps({"kind": "activities", "items": [
        {"id": "1", "date": "2026-11-30", "start": "06:15", "sport": "Ride", "minutes": 54},
        {"id": "2", "date": "2026-11-30", "start": "06:16", "sport": "Ride", "minutes": 54},
        {"id": "3", "date": "2026-11-30", "start": "18:48", "sport": "WeightTraining", "minutes": 83},
    ]}))
    ingest.ingest_file(f)
    ingest.ingest_file(f)  # idempotent
    acts = store.load_log(date(2026, 11, 30))["activities"]
    assert [a["id"] for a in acts] == ["1", "3"]


def test_tick_accumulates_minutes_and_core_status(lifeos):
    from lifeos import habits, ingest, store
    d = date(2026, 12, 15)
    ingest.tick(d, "reading", minutes=10)
    ingest.tick(d, "reading", minutes=15)
    ingest.tick(d, "meditation", minutes=5)
    st = habits.core_status(store.load_log(d))
    assert st["reading"] is True and st["meditation"] is True
    lv = habits.core_levels(store.load_log(d))
    assert lv["reading"] == "full" and lv["meditation"] == "part"


def test_wake_target_steps_down_after_good_week(lifeos):
    from lifeos import plan, store
    prof = store.profile()
    good = [{"sleep": {"wake": "05:55"}}] * 5 + [{"sleep": {"wake": "08:00"}}] * 2
    bad = [{"sleep": {"wake": "08:00"}}] * 7
    assert plan.next_wake_target({"wake_target": "06:00"}, good, prof)[0] == "05:45"
    assert plan.next_wake_target({"wake_target": "06:00"}, bad, prof)[0] == "06:00"
    assert plan.next_wake_target({"wake_target": "05:00"}, good, prof)[0] == "05:00"


def test_focus_picks_weakest_then_priority(lifeos):
    from lifeos import plan
    pool = [
        {"id": "a", "name": "A", "unit": "days", "weekly_target": 5, "priority": 1},
        {"id": "b", "name": "B", "unit": "days", "weekly_target": 5, "priority": 3},
        {"id": "c", "name": "C", "unit": "days", "weekly_target": 5, "priority": 2},
    ]
    logs = [{"habits": {"b": {"done": True}}} for _ in range(10)]  # b fully done
    picked = [f["id"] for f in plan.pick_focus(pool, logs, [])]
    assert picked == ["c", "a"]


def test_plan_and_review_render(lifeos):
    from lifeos import plan, review
    p = plan.generate(date(2026, 12, 20))
    assert p["week_start"] == "2026-12-20" and len(p["focus"]) == 2
    assert set(p["days"]) == {"sun", "mon", "tue", "wed", "thu", "fri", "sat"}
    plan.save(p)
    md = review.render_markdown(review.week_stats(date(2026, 12, 20)))
    assert "## Core habits" in md and "## Coach notes" in md


def test_briefs(lifeos):
    from lifeos import brief
    assert "Core 5" in brief.morning(date(2026, 12, 20))
    assert "3-2-1" in brief.evening(date(2026, 12, 20))


def test_timer_session_adds_minutes_and_note(lifeos):
    from datetime import date
    from lifeos import ingest, review, store
    d = date(2026, 12, 14)
    ingest.session(d, "meditation", 10, start="06:10", mood="calm", note="busy mind, came back to breath")
    ingest.session(d, "meditation", 5, start="21:00")
    e = store.load_log(d)["habits"]["meditation"]
    assert e["minutes"] == 15 and len(e["sessions"]) == 2
    md = review.render_markdown(review.week_stats(store.week_start(d)))
    assert "came back to breath" in md


def test_app_logs_merge_and_export(lifeos):
    from datetime import date
    from lifeos import appsync, ingest, store
    d = date(2026, 12, 14)
    ingest.tick(d, "reading", minutes=10)
    appsync.merge_app_logs([{"date": "2026-12-14", "rest_day": True,
                             "habits": {"reading": {"minutes": 30, "done": True,
                                                    "sessions": [{"start": "06:00", "minutes": 30}]},
                                        "room": {"done": True}},
                             "reflection": {"checkpoints": [{"time": "10:00", "feel": "calm"}]}}])
    lg = store.load_log(d)
    assert lg["habits"]["reading"]["minutes"] == 30 and lg["habits"]["room"]["done"]
    assert lg["rest_day"] and lg["reflection"]["checkpoints"][0]["feel"] == "calm"
    st = appsync.export_state(date(2026, 12, 13))
    assert st["plan"]["week_start"] == "2026-12-13" and st["core"] and st["goals"]
    assert appsync.book_id("Man's Search for Meaning") in appsync.export_books()


def test_app_is_source_of_truth_for_minutes_and_book_history(lifeos):
    from lifeos import appsync, ingest, store
    d = date(2026, 12, 14)
    ingest.session(d, "reading", 20)
    doc = {"date": "2026-12-14", "habits": {"reading": {"minutes": 10, "done": True, "sessions": [{"minutes": 5}, {"minutes": 5}]}}}
    appsync.merge_app_logs([doc])  # one session was undone in the app; two equal ones are both kept
    r = store.load_log(d)["habits"]["reading"]
    assert r["minutes"] == 10 and len(r["sessions"]) == 2
    appsync.merge_app_books([{"title": "Grit", "status": "listening", "before": ["read"], "notes": ["Quote: x"]}])
    b = next(x for x in store.books() if x["title"] == "Grit")
    assert b["before"] == ["read"] and b["status"] == "listening" and "Quote: x" in b["notes"]


def test_time_leaks_from_app_to_review(lifeos):
    from lifeos import appsync, review, store
    appsync.merge_app_logs([
        {"date": "2026-12-14", "sleep": {"bed": "00:10", "wake": "05:20"}, "bed": {"in": "23:30", "out": "05:50"},
         "drift": [{"time": "21:30", "minutes": 40, "cue": "Bored"}, {"minutes": 20}]},
        {"date": "2026-12-15", "sleep": {"bed": "22:00", "wake": "06:00"}, "bed": {"in": "22:05", "out": "14:00"}}])
    lk = review.time_leaks([store.load_log(date(2026, 12, d)) for d in (14, 15)])
    assert (lk["drift_min"], lk["drift_count"], lk["drift_days"]) == (60, 2, 1)
    assert lk["cues"] == [("Bored", 1)]
    assert lk["avg_settle_min"] == 20 and lk["avg_lie_in_min"] == 30  # the 14:00 tap is a forgotten one
    appsync.merge_app_logs([{"date": "2026-12-14", "drift": []}])  # undone in the app
    assert store.load_log(date(2026, 12, 14))["drift"] == []


def test_journal_week_markdown(lifeos):
    from lifeos import journal, store
    log = store.load_log(date(2026, 12, 22))
    log["reflection"]["morning"] = {"feel": "grateful", "top3": ["work", " ", "swim"], "next": "pack bag"}
    log["reflection"]["evening"] = {"felt": "tired", "action": "phone out of bedroom"}
    log["habits"] = {"reading": {"done": True, "sessions": [{"start": "06:10", "book": "Atomic Habits",
                                                              "mood": "Calm", "note": "make it obvious"}]}}
    log["drift"] = [{"time": "23:10", "minutes": 25, "cue": "YouTube AI video"}]
    store.save_log(log)
    md = journal.week_markdown(date(2026, 12, 24))
    assert "week of 20 Dec 2026" in md
    assert "**Tuesday 22 Dec**" in md
    assert "Top 3: work; swim" in md
    assert "Note from Atomic Habits (reading, felt calm): make it obvious" in md
    assert "Phone drift: 25 min, at 23:10, started by: YouTube AI video" in md
    assert md.index("Morning") < md.index("Phone drift") < md.index("Evening")
    assert "Monday" not in md  # empty days left out


def test_journal_empty_week(lifeos):
    from lifeos import journal
    assert "Nothing written in the app" in journal.week_markdown(date(2026, 12, 13))
