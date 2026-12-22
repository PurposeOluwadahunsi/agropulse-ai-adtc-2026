"""Drives the real Streamlit pages, with only the AI services replaced."""

from datetime import date, timedelta

import pytest
from streamlit.testing.v1 import AppTest

import farm.db as fdb
from conftest import ROOT

PAGES = [
    "home", "smart", "consultation", "voice", "demo", "analytics", "livestock",
    "mortality", "feed", "medication", "vaccination", "eggs", "history",
    "knowledge", "statistics", "about",
]


@pytest.fixture
def app(monkeypatch):
    import core.llm
    import core.rag
    import ui.pipeline

    chunk = {"source": "FAO Animal Health Manual No.4"}
    monkeypatch.setattr(core.rag, "retrieve", lambda query, k=2: [chunk])
    monkeypatch.setattr(core.llm, "generate", lambda query, stream=True: iter(["ASSESSMENT\n", "<5 birds"]))
    monkeypatch.setattr(ui.pipeline, "run_startup", lambda lb: (True, lb.start_session(), ""))

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    return at.run()


def _open(app, page):
    app.session_state["active_page"] = page
    return app.run()


def _button(app, label):
    return next(b for b in app.button if label in b.label)


def _html(app):
    return "\n".join(m.value for m in app.markdown)


@pytest.mark.parametrize("with_data", [False, True])
def test_every_page_renders(app, with_data):
    if with_data:
        from farm.sample_data import load_sample_data
        load_sample_data()
    for page in PAGES:
        _open(app, page)
        assert not app.exception, page


def test_demo_case_can_be_analysed(app):
    _open(app, "demo")
    _button(app, "Run: Newcastle").click().run()
    assert app.text_area[0].value.startswith("My chickens are gasping")

    _button(app, "Analyze Case").click().run()
    assert not app.exception
    assert app.session_state["last_result"]["disease_name"] == "Newcastle Disease"


def test_sample_loads_and_edits_survive(app):
    _open(app, "consultation")
    app.selectbox[0].select("Respiratory").run()
    assert "gasping" in app.text_area[0].value

    app.text_area[0].set_value("edited by hand").run()
    assert app.text_area[0].value == "edited by hand"

    app.selectbox[0].select("Digestive").run()
    assert "whitish" in app.text_area[0].value


def test_model_output_is_escaped_and_reasoning_shown(app):
    _open(app, "consultation")
    app.text_area[0].set_value("twisted neck and circling")
    _button(app, "Analyze Case").click().run()
    assert "&lt;5 birds" in _html(app)
    assert "reported symptoms match Newcastle Disease" in _html(app)


def test_model_failure_keeps_triage_result(app, monkeypatch):
    import core.llm

    def broken(query, stream=True):
        raise RuntimeError("model runner crashed")

    monkeypatch.setattr(core.llm, "generate", broken)
    _open(app, "consultation")
    app.text_area[0].set_value("twisted neck and circling")
    _button(app, "Analyze Case").click().run()

    assert not app.exception
    assert any("rule-based assessment" in w.value for w in app.warning)
    assert app.session_state["last_result"]["disease_name"] == "Newcastle Disease"
    assert "Critical Condition Identified" in _html(app)


def test_overdue_vaccination_can_be_completed(app):
    fdb.vacc_add("La Sota", "Pen A", (date.today() - timedelta(days=5)).isoformat(), "")
    _open(app, "vaccination")
    _button(app, "Mark Complete").click().run()
    assert fdb.vacc_all()[0]["status"] == "completed"


def test_farm_text_is_escaped(app):
    today = date.today().isoformat()
    evil = "<img src=x>"
    fdb.ls_add(evil, evil, 5, 1, evil, today, "", "")
    fdb.mort_add(today, "Layers", 1, evil, None, "")
    fdb.feed_add(evil, "Layer Mash", 1, "", today, 5, "")
    fdb.med_add(evil, 1, "ml", "2020-01-01", evil, "", "")
    fdb.vacc_add(evil, evil, "2020-01-01", "")
    fdb.egg_add(today, 5, 0, 0, evil)
    for page in PAGES:
        _open(app, page)
        assert evil not in _html(app), page


def test_empty_feed_is_critical(app):
    fdb.feed_add("Empty", "Layer Mash", 0.0, "", date.today().isoformat(), 5.0, "")
    _open(app, "feed")
    card = next(m.value for m in app.markdown if "Empty<" in m.value)
    assert "assessment-card critical" in card


def test_blank_feed_name_is_reported(app):
    _open(app, "feed")
    _button(app, "Add Feed").click().run()
    assert any("feed name" in w.value for w in app.warning)
