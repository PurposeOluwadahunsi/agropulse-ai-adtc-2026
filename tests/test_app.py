"""Drives the real Streamlit pages, with only the AI services replaced."""

from datetime import date, timedelta

import pytest
from streamlit.testing.v1 import AppTest

import farm.db as fdb
from conftest import ROOT
from ui.demo import DEMO_CASES
from ui.pipeline import ServiceStatus

PAGES = [
    "home", "smart", "consultation", "voice", "demo", "analytics", "livestock",
    "mortality", "feed", "medication", "vaccination", "eggs", "history",
    "knowledge", "statistics", "about",
]
READY    = ServiceStatus(True, "", True, "")
NO_LLM   = ServiceStatus(False, "Ollama is not running.", True, "")
NO_INDEX = ServiceStatus(True, "", False, "The knowledge index has not been built.")
NOTHING  = ServiceStatus(False, "Ollama is not running.", False, "The knowledge index has not been built.")


def _fake_generate(query, stream=True, triage_result=None, rag_chunks=None, info=None):
    yield from ["ASSESSMENT\n", "<5 birds"]


@pytest.fixture
def start(monkeypatch):
    """Start the app with the given AI services available."""
    import ui.pipeline as pipeline

    monkeypatch.setattr(pipeline, "retrieve", lambda query, k=2: [{"source": "FAO Animal Health Manual No.4"}])
    monkeypatch.setattr(pipeline, "generate", _fake_generate)

    def run(services=READY):
        monkeypatch.setattr(pipeline, "check_services", lambda: services)
        if not services.llm_ready:
            monkeypatch.setattr(pipeline, "generate", _raising(services.llm_message))
        if not services.rag_ready:
            monkeypatch.setattr(pipeline, "retrieve", _raising(services.rag_message))
        return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()

    return run


@pytest.fixture
def app(start):
    return start()


def _raising(message):
    def fail(*args, **kwargs):
        raise RuntimeError(message)
    return fail


def _open(app, page):
    app.session_state["active_page"] = page
    return app.run()


def _button(app, label):
    return next(b for b in app.button if label in b.label)


def _html(app):
    return "\n".join(m.value for m in app.markdown)


def _analyse(app, text):
    _open(app, "consultation")
    app.text_area[0].set_value(text)
    return _button(app, "Analyze Case").click().run()


# ── Pages ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("services", [READY, NO_LLM, NO_INDEX, NOTHING], ids=["all", "no-llm", "no-index", "nothing"])
@pytest.mark.parametrize("with_data", [False, True], ids=["empty", "filled"])
def test_every_page_renders(start, services, with_data):
    app = start(services)
    if with_data:
        from farm.sample_data import load_sample_data
        load_sample_data()
        _analyse(app, "twisted neck and circling")
    for page in PAGES:
        _open(app, page)
        assert not app.exception, page
        assert not app.error, page


def test_database_failure_is_explained(monkeypatch):
    import streamlit as st

    import core.logbook as logbook
    st.cache_resource.clear()
    monkeypatch.setattr(logbook, "run_migrations", _raising("disk I/O error"))
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    st.cache_resource.clear()
    assert not app.exception
    assert "could not be opened" in app.error[0].value
    assert "disk I/O" not in app.error[0].value


# ── Consultation ──────────────────────────────────────────────────

@pytest.mark.parametrize("case", DEMO_CASES, ids=lambda c: c["id"])
def test_demo_case_can_be_analysed(app, case):
    _open(app, "demo")
    _button(app, f"Run: {case['title']}").click().run()
    assert app.text_area[0].value == case["query"]

    _button(app, "Analyze Case").click().run()
    assert not app.exception
    assert app.text_area[0].value == case["query"]
    assert app.session_state["last_result"]["disease_name"] == case["title"]
    assert "not the probability" in _html(app)


def test_sample_loads_and_edits_survive(app):
    _open(app, "consultation")
    app.selectbox[0].select("Respiratory").run()
    assert "gasping" in app.text_area[0].value

    app.text_area[0].set_value("edited by hand").run()
    assert app.text_area[0].value == "edited by hand"

    app.selectbox[0].select("Digestive").run()
    assert "whitish" in app.text_area[0].value


def test_empty_consultation_is_refused(app):
    _analyse(app, "   ")
    assert any("describe your observations" in w.value for w in app.warning)
    assert app.session_state["last_result"] is None


def test_model_output_is_escaped_and_reasoning_shown(app):
    _analyse(app, "twisted neck and circling")
    assert "&lt;5 birds" in _html(app)
    assert "reported symptoms match Newcastle Disease" in _html(app)


def test_uncertain_and_denied_signs_are_shown(app):
    _analyse(app, "wattles are swollen and the comb is pale, no coughing")
    html = _html(app)
    assert "cannot tell them apart" in html
    assert "Coccidiosis" in html and "pale comb" in html
    assert "Reported as absent: coughing" in html
    assert "only after a veterinarian has confirmed" in html
    assert "Veterinary Referral Required" in html


def test_deaths_without_a_match_still_lead_to_a_referral(app):
    _analyse(app, "40 of my birds died suddenly today")
    assert app.session_state["last_result"]["disease_name"] is None
    assert "Veterinary Referral Required" in _html(app)


def test_consultation_reaches_history_and_statistics(app):
    _analyse(app, "twisted neck and circling")
    for page in ("history", "statistics", "analytics"):
        _open(app, page)
        assert "Newcastle Disease" in _html(app), page


def test_home_page_shows_a_cluster_of_matching_consultations(app):
    """Two matches of one disease within a week used to crash the dashboard."""
    _analyse(app, "twisted neck and circling")
    _analyse(app, "twisted neck, green diarrhoea")
    _open(app, "home")
    assert not app.exception
    assert "Possible Newcastle Disease Cluster" in _html(app)


def test_pdf_can_be_created_from_a_consultation(app):
    _analyse(app, "twisted neck and circling")
    _button(app, "Download PDF Report").click().run()
    assert not app.exception
    assert not app.error


# ── AI services missing ───────────────────────────────────────────

def test_model_failure_keeps_triage_result_and_query(start):
    app = start(NO_LLM)
    _analyse(app, "twisted neck and circling")

    assert not app.exception
    assert any("rule-based assessment" in w.value for w in app.warning)
    assert app.session_state["last_result"]["disease_name"] == "Newcastle Disease"
    assert "Possible Critical Condition" in _html(app)
    assert app.text_area[0].value == "twisted neck and circling"


def test_advisory_can_be_retried_without_a_second_log_entry(start, monkeypatch):
    import ui.pipeline as pipeline
    from core.logbook import Logbook

    app = start(NO_LLM)
    _analyse(app, "twisted neck and circling")

    monkeypatch.setattr(pipeline, "generate", _fake_generate)
    monkeypatch.setattr(pipeline, "check_services", lambda: READY)
    _button(app, "Try the AI advisory again").click().run()

    assert not app.exception
    assert "ASSESSMENT" in _html(app)
    entries = Logbook().get_recent(10)
    assert len(entries) == 1
    assert "ASSESSMENT" in entries[0]["ai_response"]
    app.run()       # AppTest keeps elements of the interrupted run until the next one
    assert not any("Try the AI" in b.label for b in app.button)


def test_status_is_honest_and_can_be_rechecked(start, monkeypatch):
    import ui.pipeline as pipeline

    app  = start(NOTHING)
    html = _html(app)
    assert "AI Model Unavailable" in html and "Knowledge Search Unavailable" in html
    assert "AI Model Ready" not in html
    assert "Ollama is not running." in app.warning[0].value

    monkeypatch.setattr(pipeline, "check_services", lambda: READY)
    _button(app, "Check AI again").click().run()
    assert "AI Model Ready" in _html(app)
    assert not app.warning


def test_farm_records_can_be_saved_without_ai(start):
    app = start(NOTHING)
    _open(app, "feed")
    app.text_input[0].set_value("Layer Mash A")
    _button(app, "Add Feed").click().run()
    assert [f["name"] for f in fdb.feed_all()] == ["Layer Mash A"]


# ── Voice ─────────────────────────────────────────────────────────

def test_transcript_reaches_the_consultation(app, monkeypatch):
    import voice.stt as stt
    monkeypatch.setattr(stt, "record_and_transcribe", lambda **kw: ("twisted neck and circling", None))
    _open(app, "voice")
    _button(app, "Record Voice Input").click().run()
    assert not app.exception
    assert app.session_state["active_page"] == "consultation"
    assert app.session_state["observation_input"] == "twisted neck and circling"


def test_voice_failure_is_contained(app, monkeypatch):
    import voice.stt as stt

    def crash(**kwargs):
        raise OSError("PortAudio library not found")

    monkeypatch.setattr(stt, "record_and_transcribe", crash)
    _open(app, "voice")
    _button(app, "Record Voice Input").click().run()
    assert not app.exception
    assert "Please type instead" in app.error[0].value
    _open(app, "livestock")
    assert not app.exception


# ── Farm pages ────────────────────────────────────────────────────

def test_overdue_vaccination_can_be_completed(app):
    fdb.vacc_add("La Sota", "Pen A", (date.today() - timedelta(days=5)).isoformat(), "")
    _open(app, "vaccination")
    _button(app, "Mark Complete").click().run()
    assert fdb.vacc_all()[0]["status"] == "completed"


def test_stored_text_is_escaped_on_every_page(app):
    """Every text column of every table, including values the forms do not offer."""
    from core.logbook import Logbook, LogEntry

    today = date.today().isoformat()
    evil  = "<img src=x>"
    fdb.ls_add(evil, evil, 5, 1, evil, today, evil, evil)
    fdb.mort_add(today, evil, 1, evil, None, evil)
    fdb.feed_add(evil, evil, 1, evil, today, 5, evil)
    fdb.med_add(evil, 1, evil, "2020-01-01", evil, evil, evil)
    fdb.med_add("odd date", 1, "ml", evil, "", "", "")
    fdb.vacc_add(evil, evil, "2020-01-01", evil)
    fdb.egg_add(today, 5, 0, 0, evil)
    lb = Logbook(); sid = lb.start_session()
    for _ in range(3):
        lb.write_entry(LogEntry(sid, evil, evil, True, evil, evil, "critical", 9, "high", [evil], True, [evil], 5))
    app.session_state["history"] = lb.get_recent(50)
    app.session_state["stats"]   = lb.get_stats()
    for page in PAGES:
        _open(app, page)
        assert not app.exception, page
        assert evil not in _html(app), page


def test_result_fields_are_escaped(app):
    from ui.pipeline import run_analysis
    from core.logbook import Logbook

    lb     = Logbook()
    result = run_analysis("twisted neck", lb.start_session(), lb)
    evil   = "<img src=x>"
    for key, value in list(result.items()):
        if key == "severity":
            continue
        if isinstance(value, str):
            result[key] = evil
        elif isinstance(value, list):
            result[key] = [{"name": evil, "score": 5, "severity": "low", "signs": [evil]}] if key == "alternatives" else [evil]
    app.session_state["last_result"] = result
    _open(app, "consultation")
    assert not app.exception
    assert evil not in _html(app)


def test_empty_feed_is_critical(app):
    fdb.feed_add("Empty", "Layer Mash", 0.0, "", date.today().isoformat(), 5.0, "")
    _open(app, "feed")
    card = next(m.value for m in app.markdown if "Empty<" in m.value)
    assert "assessment-card critical" in card


def test_stock_update_starts_from_the_current_quantity(app):
    fdb.feed_add("Mash", "Layer Mash", 80.0, "", date.today().isoformat(), 5.0, "")
    _open(app, "feed")
    _button(app, "Update Quantity").click().run()
    assert fdb.feed_all()[0]["quantity_kg"] == 80.0


@pytest.mark.parametrize("page, button, message", [
    ("feed", "Add Feed", "feed name"),
    ("medication", "Add", "medicine name"),
    ("vaccination", "Schedule", "vaccine name"),
])
def test_blank_names_are_reported(app, page, button, message):
    _open(app, page)
    [b for b in app.button if b.label.startswith(button)][0].click().run()
    assert any(message in w.value for w in app.warning)


def test_broken_eggs_cannot_exceed_total(app):
    _open(app, "eggs")
    app.number_input[1].set_value(5)
    _button(app, "Log").click().run()
    assert any("Broken eggs" in w.value for w in app.warning)
    assert fdb.egg_all() == []


def test_backup_button(app, tmp_path):
    _open(app, "about")
    _button(app, "Create Backup").click().run()
    assert "Backup saved" in app.success[0].value
    assert len(list((tmp_path / "backups").glob("*.db"))) == 1


def test_no_page_claims_authority_or_accuracy(app):
    _analyse(app, "twisted neck and circling, green diarrhoea")
    pages = []
    for page in PAGES:
        _open(app, page)
        pages.append(_html(app).lower())
    text = "\n".join(pages)
    for claim in ("% authority", "% accurate", "% confidence", "high confidence", "clinically proven"):
        assert claim not in text
