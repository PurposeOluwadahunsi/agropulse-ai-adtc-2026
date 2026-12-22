"""PDF export. Text is read back from the PDF to prove it arrived unchanged."""

import io
import re

import pytest

from knowledge.ingest import _split_text
from ui.reports import FONT_PATH, generate_pdf_report

pypdf = pytest.importorskip("pypdf")

BASE = {
    "disease_name": "Newcastle Disease", "severity": "critical", "confidence": "high",
    "triage_matched": True, "matched_symptoms": ["gasping"], "denied_symptoms": ["coughing"],
    "vet_referral": True, "query": "birds gasping", "ai_response": "Isolate them.",
    "alternatives": [{"name": "Fowl Cholera", "score": 5, "severity": "critical"}], "ambiguous": True,
    "first_aid": "Isolate birds.", "biosecurity": ["Disinfect."], "when_to_call_vet": "At once.",
    "rag_sources": ["FAO Manual"], "log_id": 7,
}
DYNAMIC = ["disease_name", "severity", "matched_symptoms", "denied_symptoms", "query", "ai_response", "alternatives",
           "first_aid", "biosecurity", "when_to_call_vet", "rag_sources", "log_id"]

TEXTS = {
    "html":      "<b>bold</b> <script>alert(1)</script> <img src=x>",
    "xml":       "<?xml version='1.0'?><a><b/></a> ]]> <!-- x -->",
    "unclosed":  "<b> <font color='red'> </para> <br",
    "ampersand": "A & B &amp; &lt; &nosuch; &#0;",
    "quotes":    "\"double\" 'single'",
    "unicode":   "Àwọn adìẹ ń kọ́ ṣ ɓ ɗ ƙ ≥ 38°C",
}


def _read(pdf: bytes) -> str:
    assert pdf.startswith(b"%PDF")
    return "\n".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf)).pages)


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _with(field: str, text) -> dict:
    if field == "alternatives":
        return {**BASE, field: [{"name": text, "score": 5, "severity": "low"}]}
    return {**BASE, field: [text] if isinstance(BASE[field], list) else text}


@pytest.mark.parametrize("text", TEXTS.values(), ids=TEXTS)
@pytest.mark.parametrize("field", DYNAMIC)
def test_every_field_shows_any_text_as_written(field, text):
    out = _squash(_read(generate_pdf_report(_with(field, text))))
    expected = _squash(text.upper() if field == "severity" else text)
    if field == "disease_name":                       # also used inside the risk reasons
        assert out.count(expected) >= 2
    if field == "severity":
        out, expected = out.lower(), expected.lower()
    assert expected in out


@pytest.mark.parametrize("field, empty", [
    (f, e) for f in DYNAMIC for e in ([None, [], [""]] if isinstance(BASE[f], list) and f != "alternatives"
                                      else [None, []] if f == "alternatives" else [None, "", "  "])
])
def test_missing_values(field, empty):
    result = {**BASE, field: empty}
    assert "Responsible AI Disclaimer" in _read(generate_pdf_report(result))


def test_completely_empty_result():
    text = _read(generate_pdf_report({}))
    assert "No match" in text
    assert "No AI advisory was available" in text


def test_long_content_is_complete_and_spans_pages():
    words = [f"word{i}" for i in range(6000)]
    pdf   = generate_pdf_report({**BASE, "ai_response": " ".join(words), "first_aid": "Step. " * 800 + "LAST-STEP"})
    text  = _read(pdf)
    assert len(pypdf.PdfReader(io.BytesIO(pdf)).pages) > 5
    assert all(w in text for w in (words[0], words[2500], words[-1], "LAST-STEP"))


def test_long_unbroken_text():
    assert _squash(_read(generate_pdf_report({**BASE, "query": "x" * 5000}))).count("x") >= 5000


def test_new_lines_and_control_characters():
    text = _read(generate_pdf_report({**BASE, "ai_response": "one\r\ntwo\n\n\nthree\x00\x07 four"}))
    assert re.search(r"one\s*\n\s*two\s*\n\s*three four", text)


def test_wording_is_honest():
    text = _squash(_read(generate_pdf_report(BASE)))
    assert _squash("rule-based, not a probability") in text
    assert "Fowl" in text and _squash("Reported as absent: coughing") in text
    assert _squash("Not checked by a veterinarian") in text
    assert "%" not in text


def test_unicode_font_is_shipped_with_its_licence():
    assert FONT_PATH.exists()
    assert (FONT_PATH.parent / "LICENSE_DEJAVU").exists()


# ── Splitting PDFs for the knowledge base ─────────────────────────

def test_split_text_covers_long_unbroken_strings():
    chunks = _split_text("intro words " + "x" * 2000, 800, 100)
    assert len(chunks) == 3
    assert all(len(c) <= 800 for c in chunks)


def test_split_text_keeps_every_word():
    words = [f"w{i}" for i in range(1000)]
    chunks = _split_text(" ".join(words), 800, 100)
    assert set(words) <= set(" ".join(chunks).split())
