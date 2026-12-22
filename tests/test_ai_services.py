"""
The model, the knowledge index and the pipeline around them, when they work and
when they do not. The ollama and chromadb packages are replaced by small fakes.
"""

import sys
import types

import pytest

import core.embedder as embedder
import core.llm as llm
import core.rag as rag
import ui.pipeline as pipeline
from core.logbook import Logbook
from core.triage import triage

QUERY = "twisted neck and circling"
CHUNK = {
    "text": "Isolate birds.", "disease_name": "Newcastle Disease", "chunk_type": "treatment",
    "source": "FAO Manual", "source_title": "FAO Manual", "source_section": "Treatment",
}


def _piece(text, done=False, reason=None):
    return {"message": {"content": text}, "done": done, "done_reason": reason}


@pytest.fixture
def ollama(monkeypatch):
    """A fake ollama package. Tests set .models and .answer."""
    state = types.SimpleNamespace(
        models=[{"name": "phi3:mini"}], answer=[_piece("Isolate"), _piece(" now."), _piece("", True, "stop")],
        calls=[], timeouts=[])

    class Client:
        def __init__(self, host, timeout):
            state.timeouts.append(timeout)

        def list(self):
            if isinstance(state.models, Exception):
                raise state.models
            return {"models": state.models}

        def chat(self, **kwargs):
            state.calls.append(kwargs)
            for item in state.answer:
                if isinstance(item, Exception):
                    raise item
                yield item

    monkeypatch.setitem(sys.modules, "ollama", types.SimpleNamespace(Client=Client))
    return state


@pytest.fixture
def lb():
    return Logbook()


# ── Model status ──────────────────────────────────────────────────

def test_status_ready(ollama):
    assert llm.get_llm_status() == (True, "")


def test_status_when_ollama_is_off(ollama):
    ollama.models = ConnectionError("refused")
    ready, message = llm.get_llm_status()
    assert not ready and "ollama serve" in message


def test_status_when_model_is_not_installed(ollama):
    ollama.models = [{"name": "llama3:8b"}]
    ready, message = llm.get_llm_status()
    assert not ready and "ollama pull phi3:mini" in message


def test_status_when_package_is_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "ollama", None)
    ready, message = llm.get_llm_status()
    assert not ready and "pip install" in message


def test_every_request_has_a_time_limit(ollama):
    list(llm.generate(QUERY, rag_chunks=[CHUNK]))
    assert ollama.timeouts and all(ollama.timeouts)


# ── Generation ────────────────────────────────────────────────────

def test_answer_is_streamed(ollama):
    info = {}
    assert list(llm.generate(QUERY, rag_chunks=[CHUNK], info=info)) == ["Isolate now."]
    assert info == {"truncated": False}
    assert llm.generate_simple(QUERY) == "Isolate now."


@pytest.mark.parametrize("text, expected", [
    ("Give Amprolium 20% at 30ml per 1 end with water.", "Give Amprolium {} at {} per 1 end with water."),
    ("Use 30 ml per 10 litres of water for 5-7 days.",   "Use {} of water for 5-7 days."),
    ("Dose 10mg/kg body weight, or 0.5 - 1 g per litre", "Dose {} body weight, or {}"),
    ("2 teaspoons in 4 liters",                          "{}"),
    ("Birds aged 3-6 weeks, day 14, 200 birds, FAO Manual No.4", "Birds aged 3-6 weeks, day 14, 200 birds, FAO Manual No.4"),
])
def test_doses_are_removed(text, expected):
    assert llm.remove_doses(text) == expected.replace("{}", llm.DOSE_REMOVED)


def test_a_dose_split_over_tokens_is_removed(ollama):
    ollama.answer = [_piece(t) for t in ("Give", " Ampro", "lium 3", "0", " m", "l per", " 10 lit", "res.", " Then", " rest.")]
    ollama.answer.append(_piece("", True, "stop"))
    pieces = list(llm.generate(QUERY, rag_chunks=[CHUNK]))
    assert "".join(pieces) == f"Give Amprolium {llm.DOSE_REMOVED}. Then rest."
    assert len(pieces) == 2                             # still arrives in parts


def test_no_dose_from_the_knowledge_base_reaches_the_model():
    from core.triage import get_triage_engine
    for disease in get_triage_engine()._diseases:
        result = triage(". ".join(disease["symptoms"]))
        chunk  = {**CHUNK, "disease_name": disease["name"], "text": disease["treatment"]}
        prompt = llm.build_system_prompt(result, [chunk])
        assert llm.remove_doses(prompt) == prompt, disease["name"]
        assert result.first_aid.split(".")[0] in prompt


def test_length_limit_is_reported(ollama):
    ollama.answer = [_piece("Isolate"), _piece("", True, "length")]
    info = {}
    list(llm.generate(QUERY, rag_chunks=[CHUNK], info=info))
    assert info["truncated"]


@pytest.mark.parametrize("answer, message", [
    ([_piece("", True, "stop")],                           "empty"),
    ([_piece("  \n"), _piece("", True, "stop")],           "empty"),
    ([_piece("Isolate the")],                              "before finishing"),
    ([_piece("Isolate"), TimeoutError("timed out")],       "before finishing"),
    ([RuntimeError("out of memory at 0x7f")],              "before finishing"),
])
def test_bad_answers_are_errors(ollama, answer, message):
    ollama.answer = answer
    with pytest.raises(RuntimeError, match=message) as error:
        list(llm.generate(QUERY, rag_chunks=[CHUNK]))
    assert "0x7f" not in str(error.value)


def test_prompt_contains_the_context_and_no_percentages(ollama):
    chunk = {**CHUNK, "disease_name": "Fowl Cholera"}
    list(llm.generate("wattles are swollen and the comb is pale", rag_chunks=[chunk]))
    prompt = ollama.calls[0]["messages"][0]["content"]
    assert "Isolate birds." in prompt
    assert "Coccidiosis" in prompt                     # the alternative
    assert "match strength" in prompt
    assert "%" not in prompt


def test_unrelated_passages_are_left_out(ollama):
    other    = {**CHUNK, "disease_name": "Egg Drop Syndrome", "text": "Shell-less eggs."}
    document = {**CHUNK, "disease_name": "farm calendar", "chunk_type": "document", "text": "Local vaccination calendar."}
    list(llm.generate(QUERY, rag_chunks=[CHUNK, other, document]))
    prompt = ollama.calls[0]["messages"][0]["content"]
    assert "Isolate birds." in prompt and "Local vaccination calendar." in prompt
    assert "Egg Drop Syndrome" not in prompt
    # Without a match there is no basis for leaving anything out
    assert llm.relevant_chunks(triage("lighting advice"), [CHUNK, other]) == [CHUNK, other]


def test_prompt_shows_no_score(ollama):
    list(llm.generate(QUERY, rag_chunks=[CHUNK]))
    assert "score" not in ollama.calls[0]["messages"][0]["content"].split("TRIAGE MATCH (")[1].lower()


def test_veterinary_advice_is_requested_before_the_model_can_run_out_of_room():
    sections = llm.SYSTEM_PROMPT.split("REQUIRED OUTPUT SECTIONS")[1]
    assert sections.index("VETERINARY RECOMMENDATION") < sections.index("IMMEDIATE ACTIONS")


def test_longest_prompt_fits_the_context_window():
    """Ollama silently drops the start of a prompt that is too long."""
    from core.triage import get_triage_engine
    chunks  = [{**CHUNK, "text": "x" * 1000}] * 2
    longest = max(
        len(llm.build_system_prompt(triage(". ".join(d["symptoms"])), chunks))
        for d in get_triage_engine()._diseases
    )
    # About 3.5 characters per token for English text of this kind
    assert longest / 3.5 + llm.MAX_TOKENS < llm.NUM_CTX


def test_model_is_not_asked_without_any_reference_text(ollama):
    with pytest.raises(RuntimeError, match="reference text"):
        list(llm.generate("how do I build a coop", rag_chunks=[]))
    assert ollama.calls == []


def test_triage_alone_is_enough_context(ollama, monkeypatch):
    monkeypatch.setattr(llm, "retrieve", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no index")))
    assert list(llm.generate(QUERY)) == ["Isolate now."]


# ── Knowledge index ───────────────────────────────────────────────

def test_missing_index_is_explained_and_not_created():
    with pytest.raises(RuntimeError, match="ingest.py"):
        rag.get_or_create_collection()
    assert not rag.VECTORSTORE_PATH.exists()


def _fake_chroma(monkeypatch, client):
    monkeypatch.setitem(sys.modules, "chromadb", types.SimpleNamespace(PersistentClient=client))
    monkeypatch.setitem(sys.modules, "chromadb.config", types.SimpleNamespace(Settings=lambda **k: None))
    rag.VECTORSTORE_PATH.mkdir()
    (rag.VECTORSTORE_PATH / "chroma.sqlite3").write_bytes(b"damaged")


def test_damaged_index_is_explained_and_kept(monkeypatch):
    def broken(**kwargs):
        raise ValueError("file is not a database")
    _fake_chroma(monkeypatch, broken)
    with pytest.raises(RuntimeError, match="farm records are not affected"):
        rag.get_or_create_collection()
    assert (rag.VECTORSTORE_PATH / "chroma.sqlite3").read_bytes() == b"damaged"


@pytest.mark.parametrize("names, count", [([], 0), (["agropulse_knowledge"], 0)])
def test_empty_index_is_explained(monkeypatch, names, count):
    client = types.SimpleNamespace(
        list_collections=lambda: [types.SimpleNamespace(name=n) for n in names],
        get_collection=lambda name: types.SimpleNamespace(count=lambda: count))
    _fake_chroma(monkeypatch, lambda **k: client)
    with pytest.raises(RuntimeError, match="has not been built"):
        rag.get_or_create_collection()


def test_retrieval_uses_the_embedding_and_removes_duplicates(monkeypatch):
    seen = {}

    class Collection:
        def count(self):
            return 3

        def query(self, **kwargs):
            seen.update(kwargs)
            meta = {"disease_name": "Newcastle Disease", "chunk_type": "treatment", "source": "FAO Manual"}
            return {"documents": [["a", "b", "c"]], "distances": [[0.1, 0.2, 0.3]],
                    "metadatas": [[meta, meta, {**meta, "chunk_type": "prevention"}]]}

    monkeypatch.setattr(rag, "_collection", Collection())
    monkeypatch.setattr(rag, "embed_text", lambda text: [float(len(text))])
    chunks = rag.retrieve("  cough ", k=2)
    assert seen["query_embeddings"] == [[5.0]]
    assert [c["text"] for c in chunks] == ["a", "c"]


def test_missing_embedding_model_names_the_command(monkeypatch, tmp_path):
    monkeypatch.setattr(embedder, "MODEL_DIR", tmp_path / "nothing")
    embedder.get_embedder.cache_clear()
    with pytest.raises(RuntimeError, match="download_embedding_model.py"):
        embedder.get_embedder()


def test_failed_ingestion_keeps_the_old_index(monkeypatch):
    import knowledge.ingest as ingest

    def no_model(texts):
        raise RuntimeError("model missing")

    monkeypatch.setattr(ingest, "embed_batch", no_model)
    monkeypatch.setattr(ingest, "reset_collection", lambda client: pytest.fail("index was deleted"))
    with pytest.raises(RuntimeError, match="model missing"):
        ingest.run_ingestion()


def test_importing_the_app_does_not_load_the_ai_packages():
    import subprocess

    from conftest import ROOT
    code = ("import sys, ui.pipeline, farm.pages, ui.pages; "
            "print([m for m in ('torch','chromadb','sentence_transformers','whisper','ollama') if m in sys.modules])")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert done.stdout.strip() == "[]", done.stderr


# ── Pipeline ──────────────────────────────────────────────────────

def test_check_services_never_raises(ollama, monkeypatch):
    ollama.models = ConnectionError("refused")
    status = pipeline.check_services()
    assert not status.llm_ready and not status.rag_ready and not status.all_ready
    assert "ingest.py" in status.rag_message


def test_full_consultation_is_saved(ollama, lb, monkeypatch):
    monkeypatch.setattr(pipeline, "retrieve", lambda q, k: [CHUNK])
    stages, tokens = [], []
    result = pipeline.run_analysis(QUERY, lb.start_session(), lb, on_stage=stages.append, on_token=tokens.append)

    assert stages == ["triage", "advice", "saving"]
    assert tokens == ["Isolate now."]
    assert result["ai_response"] == "Isolate now."
    assert not result["llm_failed"]
    row = lb.get_recent(1)[0]
    assert (row["id"], row["user_input"], row["ai_response"]) == (result["log_id"], QUERY, "Isolate now.")
    assert row["rag_sources"] == ["FAO Manual"]


def test_ai_still_answers_when_only_the_index_is_missing(ollama, lb):
    result = pipeline.run_analysis(QUERY, lb.start_session(), lb)
    assert result["ai_response"] == "Isolate now."
    assert "ingest.py" in result["rag_error"]


@pytest.mark.parametrize("answer", [
    [_piece("Give 5")], [_piece("", True, "stop")], [_piece("Give 5"), TimeoutError()], [ConnectionError()],
], ids=["cut off", "empty", "timeout", "refused"])
def test_failed_generation_keeps_triage_and_invents_nothing(ollama, lb, answer):
    ollama.answer = answer
    result = pipeline.run_analysis(QUERY, lb.start_session(), lb)
    assert result["disease_name"] == "Newcastle Disease"
    assert result["query"] == QUERY
    assert result["llm_failed"] and result["llm_error"]
    assert result["ai_response"] == ""
    assert lb.get_recent(1)[0]["ai_response"] == ""


def test_logbook_failure_keeps_the_result(ollama, lb, monkeypatch):
    def full(entry):
        raise RuntimeError("database or disk is full")
    monkeypatch.setattr(lb, "write_entry", full)
    result = pipeline.run_analysis(QUERY, "session", lb)
    assert result["disease_name"] == "Newcastle Disease"
    assert "could not be saved" in result["log_error"]
    assert "disk is full" not in result["log_error"]


def test_retry_updates_the_same_entry(ollama, lb):
    ollama.answer = [ConnectionError()]
    first = pipeline.run_analysis(QUERY, lb.start_session(), lb)
    ollama.answer = [_piece("Isolate", True, "stop")]
    second = pipeline.retry_advisory(first, lb)
    assert second["ai_response"] == "Isolate"
    assert first["ai_response"] == ""
    assert [e["ai_response"] for e in lb.get_recent(5)] == ["Isolate"]


def test_farm_alerts_are_added_above_the_advisory(ollama, lb):
    from datetime import date

    import farm.db as fdb
    fdb.feed_add("Layer Mash", "Layer Mash", 5, "", date.today().isoformat(), 5, "")
    result = pipeline.run_analysis(QUERY, lb.start_session(), lb)
    assert result["ai_response"].startswith("[Farm data noted: FEED ALERT")
    assert "do not invent" not in result["ai_response"]


def test_terminal_version_survives_without_ai(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    import main
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    monkeypatch.setattr(sys, "argv", ["main.py", "--demo"])
    monkeypatch.setitem(sys.modules, "ollama", None)
    main.main()
    out = capsys.readouterr().out
    assert out.count("rule-based result above still applies") == 3
    assert "Total queries saved to logbook: 3" in out
