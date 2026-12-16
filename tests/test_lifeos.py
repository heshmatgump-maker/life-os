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


def test_sleep_rule_handles_after_midnight(lifeos):
    from lifeos.habits import sleep_ok
    assert sleep_ok({"bed": "21:50", "wake": "05:55"}, "06:00", "22:00") is True
    assert sleep_ok({"bed": "00:30", "wake": "05:55"}, "06:00", "22:00") is False
    assert sleep_ok({"bed": "21:30", "wake": "07:30"}, "06:00", "22:00") is False
    assert sleep_ok(None, "06:00", "22:00") is None


def test_diet_rule(lifeos):
    from lifeos.habits import diet_ok
    n = {"kcal": 1800, "kcal_tolerance": 100, "protein_min_g": 120}
    assert diet_ok({"kcal": 1850, "protein_g": 130}, n) is True
    assert diet_ok({"kcal": 2200, "protein_g": 150}, n) is False
    assert diet_ok({"kcal": 1700, "protein_g": 90}, n) is False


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
    assert st["reading"] is True and st["meditation"] is False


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
