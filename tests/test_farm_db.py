"""Farm records and logbook against a temporary database."""

from datetime import date, timedelta

import farm.db as fdb
from core.logbook import LogEntry, Logbook


def _day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def test_overdue_vaccination_stays_overdue_until_completed():
    fdb.vacc_add("La Sota", "Pen A", _day(-5), "")
    fdb.vacc_add("Gumboro", "Pen B", _day(3), "")

    assert [len(fdb.vacc_overdue()) for _ in range(3)] == [1, 1, 1]
    assert [v["vaccine"] for v in fdb.vacc_upcoming()] == ["Gumboro"]

    fdb.vacc_complete(fdb.vacc_overdue()[0]["id"], _day(0))
    assert fdb.vacc_overdue() == []


def test_medicine_alerts():
    fdb.med_add("Old", 50, "ml", _day(-1), "", "", "")
    fdb.med_add("Soon", 50, "ml", _day(3), "", "", "")
    fdb.med_add("Fine", 50, "ml", _day(90), "", "", "")
    alerts = fdb.med_alerts()
    assert [m["name"] for m in alerts["expired"]] == ["Old"]
    assert [m["name"] for m in alerts["expiring_soon"]] == ["Soon"]


def test_mortality_rate_without_birds_is_zero():
    fdb.mort_add(_day(0), "Layers", 3, "", None, "")
    assert fdb.mort_rate() == 0.0


def test_values_are_stored_literally():
    nasty = "x'); DROP TABLE livestock;--"
    fdb.ls_add(nasty, "", 10, 1, "", _day(0), "", "")
    assert fdb.ls_by_type() == {nasty: 10}


def test_logbook_round_trip():
    lb = Logbook()
    sid = lb.start_session()
    lb.write_entry(LogEntry(sid, "gasping", matched_symptoms=["gasping"],
                            disease_hit="Newcastle Disease", severity="critical"))
    row = lb.get_recent(1)[0]
    assert row["matched_symptoms"] == ["gasping"]
    assert lb.get_stats()["disease_breakdown"] == {"Newcastle Disease": 1}
    assert lb.get_session_summary(sid)["query_count"] == 1
