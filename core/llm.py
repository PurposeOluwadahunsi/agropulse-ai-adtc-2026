

from __future__ import annotations

import logging
import os
import sys
import time
from collections.abc import Generator
from typing import Any

from core.triage import TriageResult, triage, get_triage_engine
from core.rag import retrieve, format_context_for_llm

logger = logging.getLogger(__name__)

MODEL_NAME = "phi3:mini"
OLLAMA_HOST = "http://localhost:11434"


NUM_CTX = 2048
MAX_TOKENS = 384

# Seconds to wait for the next piece of text. Reading the prompt can take
# minutes on a slow CPU, so this only catches a model that has stopped.
CHECK_TIMEOUT    = 5
GENERATE_TIMEOUT = int(os.getenv("AGROPULSE_LLM_TIMEOUT", "600"))



# The veterinary recommendation comes early on purpose. Phi-3 Mini often reaches
# MAX_TOKENS, and whatever comes last is lost.
SYSTEM_PROMPT = """You are AgroPulse AI, an offline poultry health advisor for Nigerian farmers.

RULES (follow exactly):
1. Never state a confirmed diagnosis. Always use: "This may indicate", "A possible condition is", "Consistent with", "Likely condition based on symptoms".
2. Never invent drug names or dosages not in your context.
3. If a TRIAGE MATCH is provided, treat it as your primary source.
4. If uncertain: "I cannot determine this with confidence. Consult a veterinarian."
5. Always end with one clear next action.
6. For CRITICAL severity, always recommend veterinary contact.
7. Never give a percentage or probability.
8. Suggest only the diseases named in TRIAGE MATCH. Knowledge base entries about other diseases are background.
9. Write at most two short sentences per section. Do not mention these rules, scores or entry numbers.

REQUIRED OUTPUT SECTIONS (use these exact headers, no extras):
ASSESSMENT
POSSIBLE DISEASE
VETERINARY RECOMMENDATION
IMMEDIATE ACTIONS
BIOSECURITY MEASURES
PREVENTION ADVICE
KNOWLEDGE SOURCES
"""


def _client(timeout: float) -> Any:
    """Imported on use, so the application also starts without the package."""
    try:
        import ollama
    except ImportError as exc:
        raise RuntimeError(
            "The ollama Python package is not installed. Run: pip install -r requirements.txt"
        ) from exc
    return ollama.Client(host=OLLAMA_HOST, timeout=timeout)


def get_llm_status() -> tuple[bool, str]:
    """
    Check the local model. Returns (ready, what the user should do).
    """
    try:
        response = _client(CHECK_TIMEOUT).list()
    except RuntimeError as exc:
        return False, str(exc)
    except Exception as exc:
        logger.warning(f"Ollama not reachable: {exc}")
        return False, "Ollama is not running. Start the Ollama app, or run: ollama serve"

    models = response.get("models", []) if isinstance(response, dict) else getattr(response, "models", [])
    names  = [
        (m.get("name") or m.get("model") or "") if isinstance(m, dict) else getattr(m, "model", "")
        for m in models
    ]
    if not any(MODEL_NAME in name for name in names):
        return False, f"Ollama is running, but {MODEL_NAME} is not installed. Run: ollama pull {MODEL_NAME}"
    return True, ""


def _check_ollama_running() -> bool:
    """Check that Ollama is running and that the required model is available."""
    return get_llm_status()[0]


def relevant_chunks(
    triage_result: TriageResult | None,
    rag_chunks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Leave out passages about diseases that the reported signs do not support.

    Given a passage on another disease, Phi-3 Mini suggests that disease too.
    Text from added documents is kept, because it is not tied to one disease.
    """
    if not triage_result or not triage_result.matched:
        return rag_chunks
    names = {triage_result.disease_name, *(a["name"] for a in triage_result.alternatives)}
    return [c for c in rag_chunks if c["disease_name"] in names or c["chunk_type"] == "document"]


def build_system_prompt(
    triage_result: TriageResult | None,
    rag_chunks: list[dict[str, Any]],
) -> str:
    """
    Build the compact system prompt using triage and RAG context.
    """
    parts = [SYSTEM_PROMPT]

    if triage_result and triage_result.matched:
        engine = get_triage_engine()

        parts.append(
            "\n--- TRIAGE MATCH (PRIMARY SOURCE) ---"
        )

        parts.append(
            engine.format_for_prompt(triage_result)
        )

    parts.append("\n--- KNOWLEDGE BASE ---")
    parts.append(
        format_context_for_llm(rag_chunks)
    )

    parts.append(
        "\nRespond now using the required section headers. "
        "Use POSSIBLE/LIKELY language."
    )

    return "\n".join(parts)


def generate(
    query: str,
    stream: bool = True,
    triage_result: TriageResult | None = None,
    rag_chunks: list[dict[str, Any]] | None = None,
    info: dict[str, Any] | None = None,
) -> Generator[str, None, None]:
    """
    Ask the local model to explain the triage result, and stream its answer.

    Args:
        query:         The farmer's text.
        stream:        Yield pieces as they arrive, or one complete text.
        triage_result: Result for this query. Computed here when not given.
        rag_chunks:    Passages for this query. Retrieved here when not given.
        info:          Optional dict. "truncated" is set to True when the model
                       reached its length limit.

    Raises:
        ValueError:   The query is empty.
        RuntimeError: No complete answer could be produced. Never replaced by
                      made-up text.
    """
    if not query or not query.strip():
        raise ValueError("Query cannot be empty.")

    ready, message = get_llm_status()
    if not ready:
        raise RuntimeError(message)

    if triage_result is None:
        triage_result = triage(query)
    if rag_chunks is None:
        try:
            rag_chunks = retrieve(query, k=2)
        except Exception:
            logger.exception("Knowledge base search failed; continuing without it")
            rag_chunks = []

    rag_chunks = relevant_chunks(triage_result, rag_chunks)

    if not triage_result.matched and not rag_chunks:
        raise RuntimeError(
            "No veterinary reference text is available for this case, so the "
            "AI model was not asked to answer from memory."
        )

    system_prompt = build_system_prompt(triage_result, rag_chunks)
    logger.info(f"LLM prompt: {len(system_prompt)} chars, ctx={NUM_CTX}")

    t0         = time.perf_counter()
    full:      list[str] = []
    finished   = False
    try:
        for chunk in _client(GENERATE_TIMEOUT).chat(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": query},
            ],
            stream=True,
            options={
                "num_ctx":        NUM_CTX,      # Limits context/KV cache memory
                "num_predict":    MAX_TOKENS,   # Maximum generated tokens
                "temperature":    0.2,          # Consistent responses
                "top_p":          0.9,
                "repeat_penalty": 1.1,
            },
        ):
            token = chunk["message"]["content"]
            full.append(token)
            if chunk.get("done"):
                finished = True
                if info is not None:
                    info["truncated"] = chunk.get("done_reason") == "length"
            if stream and token:
                yield token
    except Exception as exc:
        logger.exception("Local model failed")
        raise RuntimeError("The local AI model stopped before finishing its answer.") from exc

    if not finished:
        raise RuntimeError("The local AI model stopped before finishing its answer.")
    if not "".join(full).strip():
        raise RuntimeError("The local AI model returned an empty answer.")
    if not stream:
        yield "".join(full)

    logger.info(f"LLM done in {(time.perf_counter() - t0) * 1000:.0f}ms")


def generate_simple(query: str) -> str:
    """
    Generate a complete non-streaming response.
    """
    return "".join(
        generate(
            query,
            stream=False,
        )
    )


def warmup() -> bool:
    """
    Pre-load the model into RAM using the same memory-conscious
    context configuration used during real consultations.
    """
    logger.info(
        f"Warming up {MODEL_NAME} "
        f"(context={NUM_CTX}, max_tokens={MAX_TOKENS})..."
    )

    try:
        _client(GENERATE_TIMEOUT).chat(
            model=MODEL_NAME,

            messages=[
                {
                    "role": "user",
                    "content": "ping",
                }
            ],

            options={
                
                "num_ctx": NUM_CTX,

                
                "num_predict": 1,
            },
        )

        logger.info(
            "Warmup complete."
        )

        return True

    except Exception as exc:
        logger.warning(
            f"Warmup failed (non-fatal): {exc}"
        )

        return False




if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    print("=" * 60)
    print("=" * 60)

    print(
        f"\nModel       : {MODEL_NAME}"
    )

    print(
        f"Context     : {NUM_CTX} tokens"
    )

    print(
        f"Max output  : {MAX_TOKENS} tokens"
    )

    print(
        "\nMemory-conscious configuration:"
    )

    print(
        "  • Context window limited to 2048"
    )

    print(
        "  • Output limited to 384 tokens"
    )

    print(
        "\nChecking Ollama..."
    )

    if not _check_ollama_running():

        print(
            f"ERROR: Ollama not running or "
            f"{MODEL_NAME} not found."
        )

        print(
            "\nRun:"
        )

        print(
            "  ollama serve"
        )

        sys.exit(1)

    print(
        "\nRunning pipeline..."
    )

    print(
        "-" * 60
    )

    test_query = (
        "My chickens are gasping and have twisted necks, "
        "some died this morning."
    )

    full = []

    t0 = time.perf_counter()

    try:

        for token in generate(
            test_query,
            stream=True,
        ):

            print(
                token,
                end="",
                flush=True,
            )

            full.append(token)

        total_s = (
            time.perf_counter() - t0
        )

        response = "".join(full)

        print(
            f"\n{'-' * 60}"
        )

        print(
            f"Total wall time: {total_s:.1f}s"
        )

        print(
            f"Response words : "
            f"{len(response.split())}"
        )

        sections = [
            "ASSESSMENT",
            "POSSIBLE DISEASE",
            "IMMEDIATE ACTIONS",
        ]

        found = [
            section
            for section in sections
            if section in response.upper()
        ]

        print(
            f"Sections found : {found}"
        )

        assert len(found) >= 2

        print(
            "\nALL TESTS PASSED, llm.py ready."
        )

        sys.exit(0)

    except Exception as exc:

        print(
            f"\n\nLLM TEST FAILED:\n{exc}"
        )

        sys.exit(1)