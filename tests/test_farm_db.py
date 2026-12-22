"""Farm records, farm calculations and the logbook, on a temporary database."""

import sqlite3
from datetime import date, timedelta

import pytest

import farm.db as fdb
from core.logbook import LogEntry, Logbook
from farm.insights import get_daily_summary
from farm.performance import compute_performance
from farm.recommendations import _mortality_trend, egg_intelligence, feed_planner, get_recommendations


def _day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


# ── Vaccination and medicine ──────────────────────────────────────

def test_overdue_vaccination_stays_overdue_until_completed():
    fdb.vacc_add("La Sota", "Pen A", _day(-5), "")
    fdb.vacc_add("Gumboro", "Pen B", _day(3), "")

    assert [len(fdb.vacc_overdue()) for _ in range(3)] == [1, 1, 1]
    assert [v["vaccine"] for v in fdb.vacc_upcoming()] == ["Gumboro"]

    fdb.vacc_complete(fdb.vacc_overdue()[0]["id"], _day(0))
    assert fdb.vacc_overdue() == []


def test_overdue_vaccination_can_be_deleted():
    fdb.vacc_add("La Sota", "Pen A", _day(-5), "")
    fdb.vacc_delete(fdb.vacc_overdue()[0]["id"])
    assert fdb.vacc_overdue() == []


def test_vaccination_due_today_is_not_overdue():
    fdb.vacc_add("La Sota", "Pen A", _day(0), "")
    assert fdb.vacc_overdue() == []
    assert len(fdb.vacc_upcoming()) == 1


def test_medicine_alerts():
    fdb.med_add("Old", 50, "ml", _day(-1), "", "", "")
    fdb.med_add("Soon", 50, "ml", _day(3), "", "", "")
    fdb.med_add("Fine", 50, "ml", _day(90), "", "", "")
    fdb.med_add("Nearly out", 5, "ml", _day(90), "", "", "")
    alerts = fdb.med_alerts()
    assert [m["name"] for m in alerts["expired"]] == ["Old"]
    assert [m["name"] for m in alerts["expiring_soon"]] == ["Soon"]
    assert [m["name"] for m in alerts["low_stock"]] == ["Nearly out"]


# ── Mortality ─────────────────────────────────────────────────────

def test_mortality_rate():
    fdb.mort_add(_day(0), "Layers", 3, "", None, "")
    assert fdb.mort_rate() == 0.0                    # no birds recorded
    fdb.ls_add("Layers", "", 100, 1, "", _day(0), "", "")
    assert fdb.mort_rate() == 3.0


def test_week_and_month_have_seven_and_thirty_days():
    for i in range(60):
        fdb.mort_add(_day(-i), "Layers", 1, "", None, "")
    assert (fdb.mort_today(), fdb.mort_week(), fdb.mort_month()) == (1, 7, 30)


@pytest.mark.parametrize("recent, before, trend", [
    (10, 10, "stable"), (11, 10, "stable"), (12, 10, "increasing"), (8, 10, "decreasing"), (5, 0, "stable"),
])
def test_mortality_trend_compares_equal_weeks(recent, before, trend):
    for i in range(7):
        fdb.mort_add(_day(-i), "Layers", recent, "", None, "")
        fdb.mort_add(_day(-7 - i), "Layers", before, "", None, "")
    assert _mortality_trend() == trend


# ── Feed ──────────────────────────────────────────────────────────

def test_feed_planner_and_low_stock():
    fdb.feed_add("Empty", "Layer Mash", 0, "", _day(0), 5, "")
    fdb.feed_add("Plenty", "Layer Mash", 100, "", _day(0), 5, "")
    fdb.feed_add("No usage set", "Layer Mash", 100, "", _day(0), 0, "")
    items = {i["name"]: i for i in feed_planner()["items"]}
    assert set(items) == {"Empty", "Plenty"}
    assert items["Empty"]["days_remaining"] == 0
    assert items["Plenty"]["days_remaining"] == 20
    assert [f["name"] for f in fdb.feed_low_stock()] == ["Empty"]
    assert get_recommendations([])[0].title == "Low Feed Stock"


# ── Eggs ──────────────────────────────────────────────────────────

def _titles():
    return [r.title for r in get_recommendations([])]


def test_no_egg_alarm_before_todays_count_is_entered():
    for i in range(1, 7):
        fdb.egg_add(_day(-i), 100, 0, 0, "")
    assert "Egg Production Drop" not in _titles()
    assert egg_intelligence()["trend"] == "Not Recorded Today"
    assert any("not recorded yet" in r for r in compute_performance([]).reasons)
    assert any("not recorded yet" in line for line in get_daily_summary([]).lines)


def test_real_egg_drop_is_reported_even_at_zero():
    for i in range(1, 7):
        fdb.egg_add(_day(-i), 100, 0, 0, "")
    fdb.egg_add(_day(0), 0, 0, 0, "")
    assert "Egg Production Drop" in _titles()
    assert egg_intelligence()["trend"] == "Below Average"


def test_two_entries_a_day_are_one_day():
    for i in range(7):
        fdb.egg_add(_day(-i), 60, 0, 0, "morning")
        fdb.egg_add(_day(-i), 40, 0, 0, "evening")
    assert fdb.egg_today() == 100
    assert fdb.egg_weekly_avg() == 100
    assert egg_intelligence()["trend"] == "Stable"


# ── Scores ────────────────────────────────────────────────────────

def test_performance_stays_between_0_and_100():
    from farm.sample_data import load_sample_data
    assert 0 <= compute_performance([]).score <= 100
    load_sample_data()
    history = [{"severity": "critical", "disease_hit": "X", "vet_needed": 1, "timestamp": f"{_day(0)} 08:00:00"}] * 20
    fdb.mort_add(_day(0), "Layers", 900, "", None, "")
    assert 0 <= compute_performance(history).score <= 100


def test_risk_score():
    from ui.risk import compute_risk_score
    from core.triage import triage
    assert compute_risk_score({})["score"] == 0
    result = triage("twisted neck and circling, green diarrhoea").to_dict()
    risk   = compute_risk_score({**result, "triage_matched": True})
    assert risk["level"] == "CRITICAL RISK"
    assert not any("confidence" in r or "%" in r for r in risk["reasons"])


def test_cluster_needs_two_recent_matches():
    from core.outbreak import detect_outbreaks
    now  = {"disease_hit": "Newcastle Disease", "severity": "critical", "timestamp": f"{_day(0)} 08:00:00"}
    old  = {**now, "timestamp": f"{_day(-30)} 08:00:00"}
    bad  = {**now, "timestamp": "not a date"}
    assert detect_outbreaks([now, old, bad]).alerts == []
    assert detect_outbreaks([now, now]).alerts[0].case_count == 2


# ── Safety of the data ────────────────────────────────────────────

def test_values_are_stored_literally():
    nasty = "x'); DROP TABLE livestock;--"
    fdb.ls_add(nasty, "", 10, 1, "", _day(0), "", "")
    assert fdb.ls_by_type() == {nasty: 10}


def test_update_accepts_known_columns_only():
    fdb.feed_add("Mash", "Layer Mash", 10, "", _day(0), 5, "")
    fid = fdb.feed_all()[0]["id"]
    fdb.feed_update(fid, quantity_kg=20)
    assert fdb.feed_all()[0]["quantity_kg"] == 20
    with pytest.raises(ValueError):
        fdb.feed_update(fid, **{"quantity_kg=0; --": 1})
    assert fdb.feed_all()[0]["quantity_kg"] == 20


def test_records_survive_a_restart(temp_db):
    fdb.ls_add("Layers", "", 10, 1, "", _day(0), "", "")
    from db.migrations import run_migrations
    run_migrations()
    with sqlite3.connect(temp_db) as conn:
        assert conn.execute("SELECT quantity FROM livestock").fetchall() == [(10,)]


def test_logbook_round_trip():
    lb = Logbook()
    sid = lb.start_session()
    ids = [lb.write_entry(LogEntry(sid, f"case {i}", matched_symptoms=["gasping"], disease_hit="Newcastle Disease",
                                   severity="critical")) for i in range(5)]
    recent = lb.get_recent(5)
    assert [r["id"] for r in recent] == ids[::-1]          # same second, still newest first
    assert recent[0]["matched_symptoms"] == ["gasping"]
    assert lb.get_stats()["disease_breakdown"] == {"Newcastle Disease": 5}
    assert lb.get_session_summary(sid)["query_count"] == 5


def test_logbook_rejects_incomplete_entries():
    lb = Logbook()
    with pytest.raises(ValueError):
        lb.write_entry(LogEntry("", "text"))
    with pytest.raises(ValueError):
        lb.write_entry(LogEntry(lb.start_session(), ""))
    with pytest.raises(RuntimeError):
        lb.write_entry(LogEntry("no such session", "text"))
