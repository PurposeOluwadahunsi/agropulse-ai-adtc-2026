"""PDF export, PDF text splitting and voice recording clean-up."""

import pytest

from knowledge.ingest import _split_text
from ui.reports import generate_pdf_report
from voice import stt

BASE = {
    "disease_name": "Newcastle Disease", "severity": "critical", "confidence": "high",
    "triage_matched": True, "matched_symptoms": ["gasping"], "vet_referral": True,
}


@pytest.mark.parametrize("query, response", [
    ("plain", "plain"),
    ("fewer than <b 5 birds & rising", "a < b & <i>c"),
    ("line break on the cut-off point", "a" * 1997 + "\n" + "b" * 50),
    (None, None),
])
def test_pdf_handles_any_text(query, response):
    pdf = generate_pdf_report({**BASE, "query": query, "ai_response": response})
    assert pdf.startswith(b"%PDF")


def test_split_text_covers_long_unbroken_strings():
    text = "intro words " + "x" * 2000
    chunks = _split_text(text, 800, 100)
    assert len(chunks) == 3
    assert all(len(c) <= 800 for c in chunks)


def test_split_text_keeps_every_word():
    words = [f"w{i}" for i in range(1000)]
    chunks = _split_text(" ".join(words), 800, 100)
    assert set(words) <= set(" ".join(chunks).split())


@pytest.mark.parametrize("fails", [False, True])
def test_recording_is_deleted(tmp_path, monkeypatch, fails):
    wav = tmp_path / "rec.wav"
    wav.write_bytes(b"audio")

    def fake_transcribe(path, language):
        assert wav.exists()
        if fails:
            raise RuntimeError("boom")
        return "my birds are coughing"

    monkeypatch.setattr(stt, "record_audio", lambda seconds: str(wav))
    monkeypatch.setattr(stt, "transcribe", fake_transcribe)

    text, error = stt.record_and_transcribe()
    assert not wav.exists()
    assert (text, error) == (("", "boom") if fails else ("my birds are coughing", None))
