"""
Startup and the consultation pipeline.

There is one pipeline. The web application and the terminal version both call
run_analysis(). It imports nothing from Streamlit, so it can be tested alone.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from core.llm     import generate, get_llm_status, relevant_chunks, warmup
from core.logbook import Logbook, LogEntry
from core.rag     import get_or_create_collection, retrieve
from core.triage  import TriageResult, triage

logger = logging.getLogger(__name__)


# ── Startup ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class ServiceStatus:
    """What the optional AI parts can do right now, and how to fix them."""
    llm_ready:   bool = False
    llm_message: str  = ""
    rag_ready:   bool = False
    rag_message: str  = ""

    @property
    def all_ready(self) -> bool:
        return self.llm_ready and self.rag_ready


def check_services() -> ServiceStatus:
    """Check the knowledge index and the local model. Never raises."""
    try:
        get_or_create_collection()
        rag_ready, rag_message = True, ""
    except Exception as exc:
        logger.warning(f"Knowledge search unavailable: {exc}")
        rag_ready   = False
        rag_message = str(exc) if isinstance(exc, RuntimeError) else "Knowledge search could not be started."

    llm_ready, llm_message = get_llm_status()
    if llm_ready:
        warmup()
    return ServiceStatus(llm_ready, llm_message, rag_ready, rag_message)


def run_startup(logbook: Logbook) -> tuple[str, ServiceStatus]:
    """
    Start a session and check the optional AI services.

    Farm records, history and rule-based triage need only the database, so a
    missing AI service never stops the application.
    """
    return logbook.start_session(), check_services()


# ── Consultation ──────────────────────────────────────────────────

def _farm_notes() -> str:
    """Farm alerts shown above the advisory. A failure here is not worth losing it."""
    try:
        from farm.context import get_farm_context
        context = get_farm_context()
    except Exception:
        logger.exception("Farm context unavailable")
        return ""
    if not any(word in context for word in ("WARNING", "ALERT", "DROP", "OVERDUE")):
        return ""
    return context.strip().split("\n", 1)[-1]        # drop the prompt-only heading


def _advise(
    query: str,
    triage_result: TriageResult,
    result: dict[str, Any],
    on_token: Callable[[str], None] | None = None,
) -> None:
    """Fill in the retrieval and AI parts of a result. Never raises."""
    t0     = time.perf_counter()
    chunks: list[dict[str, Any]] = []
    try:
        chunks = relevant_chunks(triage_result, retrieve(query, k=2))
        result["rag_error"] = ""
    except Exception as exc:
        logger.warning(f"Knowledge base search failed: {exc}")
        result["rag_error"] = str(exc) if isinstance(exc, RuntimeError) else "Knowledge search failed."
    result["rag_sources"] = list(dict.fromkeys(c["source"] for c in chunks))
    result["rag_ms"]      = int((time.perf_counter() - t0) * 1000)

    t0     = time.perf_counter()
    info:   dict[str, Any] = {}
    tokens: list[str]      = []
    try:
        for token in generate(query, stream=True, triage_result=triage_result, rag_chunks=chunks, info=info):
            tokens.append(token)
            if on_token:
                on_token(token)
        response = "".join(tokens)
        if not response.strip():
            raise RuntimeError("The local AI model returned an empty answer.")
        notes = _farm_notes()
        result["ai_response"]  = f"[Farm data noted: {notes}]\n\n{response}" if notes else response
        result["ai_truncated"] = bool(info.get("truncated"))
        result["llm_failed"]   = False
        result["llm_error"]    = ""
    except Exception as exc:
        # An unfinished answer could stop halfway through an instruction, so it
        # is dropped. The rule-based result stays.
        logger.warning(f"AI advisory unavailable: {exc}")
        result["ai_response"]  = ""
        result["ai_truncated"] = False
        result["llm_failed"]   = True
        result["llm_error"]    = str(exc) if isinstance(exc, RuntimeError) else "The local AI model failed."
    result["llm_ms"] = int((time.perf_counter() - t0) * 1000)


def run_analysis(
    query:      str,
    session_id: str,
    logbook:    Logbook,
    on_stage:   Callable[[str], None] | None = None,
    on_triage:  Callable[[TriageResult], None] | None = None,
    on_token:   Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """
    Triage, retrieval, AI advisory, logbook.

    The rule-based result is always returned. Failures of the optional parts are
    described in "rag_error", "llm_error" and "log_error".
    """
    stage = on_stage or (lambda _name: None)
    start = time.perf_counter()

    stage("triage")
    found     = triage(query)
    triage_ms = int((time.perf_counter() - start) * 1000)
    if on_triage:
        on_triage(found)

    result: dict[str, Any] = {
        "query":            query,
        "triage_matched":   found.matched,
        "disease_name":     found.disease_name,
        "disease_id":       found.disease_id,
        "severity":         found.severity,
        "confidence":       found.confidence,
        "triage_score":     found.score,
        "matched_symptoms": found.matched_symptoms,
        "denied_symptoms":  found.denied_symptoms,
        "alternatives":     found.alternatives,
        "ambiguous":        found.ambiguous,
        "vet_referral":     found.vet_referral,
        "first_aid":        found.first_aid,
        "treatment":        found.treatment,
        "prevention":       found.prevention,
        "biosecurity":      found.biosecurity,
        "when_to_call_vet": found.when_to_call_vet,
        "explanation":      found.explanation,
        "triage_ms":        triage_ms,
        "log_id":           0,
        "log_error":        "",
    }

    stage("advice")
    _advise(query, found, result, on_token)
    result["response_ms"] = int((time.perf_counter() - start) * 1000)

    stage("saving")
    try:
        result["log_id"] = logbook.write_entry(LogEntry(
            session_id       = session_id,
            user_input       = query,
            ai_response      = result["ai_response"],
            triage_matched   = found.matched,
            disease_hit      = found.disease_name,
            disease_id       = found.disease_id,
            severity         = found.severity,
            triage_score     = found.score,
            triage_conf      = found.confidence,
            matched_symptoms = found.matched_symptoms,
            vet_needed       = found.vet_referral,
            rag_sources      = result["rag_sources"],
            response_ms      = result["response_ms"],
        ))
    except Exception:
        logger.exception("Consultation could not be saved")
        result["log_error"] = "This consultation could not be saved to the logbook. Note the result down before you leave this page."
    return result


def retry_advisory(result: dict[str, Any], logbook: Logbook) -> dict[str, Any]:
    """Ask for the AI advisory again, and add it to the saved consultation."""
    updated = dict(result)
    _advise(result["query"], triage(result["query"]), updated)
    if updated["ai_response"] and updated.get("log_id"):
        try:
            logbook.update_ai_response(updated["log_id"], updated["ai_response"], updated["rag_sources"])
        except Exception:
            logger.exception("Advisory could not be saved")
            updated["log_error"] = "The advisory could not be saved to the logbook."
    return updated


def get_farm_status(entries: list[dict[str, Any]]) -> tuple[str, str]:
    if not entries:
        return "No Data", ""
    recent     = entries[:3]
    severities = [e.get("severity") for e in recent]
    if "critical" in severities:
        return "Critical", "critical"
    if "moderate" in severities:
        return "Watch", "watch"
    return "Healthy", "healthy"
