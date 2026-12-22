"""
main.py

AgroPulse AI — Terminal Demo (Sprint 2)

End-to-end pipeline:
    Farmer query
        → Triage (rule-based, instant)
        → RAG retrieval (ChromaDB)
        → LLM generation (Phi-3 Mini via Ollama, streamed)
        → Auto-save to farm logbook (SQLite)

Usage:
    python main.py            # interactive REPL
    python main.py --demo     # run 3 preset demo queries non-interactively
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

from core.logbook import Logbook
from core.triage  import STRENGTH_LABELS, TriageResult
from ui.pipeline  import ServiceStatus, check_services, run_analysis

# ─────────────────────────────────────────────
# Logging
# ─────────────────────────────────────────────
# logs/ must exist before FileHandler opens its file.
Path("logs").mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.WARNING,          # Suppress info noise in terminal demo
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[
        logging.FileHandler("logs/agropulse.log", encoding="utf-8"),
        logging.StreamHandler(sys.stderr),
    ],
)

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# Display helpers
# ─────────────────────────────────────────────

BANNER = """
╔══════════════════════════════════════════════════════╗
║           AgroPulse AI — Poultry Advisory            ║
║      Offline AI Assistant for Nigerian Farmers       ║
╚══════════════════════════════════════════════════════╝
"""

SEPARATOR = "─" * 56


def print_banner() -> None:
    print(BANNER)


def print_triage_result(result: TriageResult) -> None:
    """Print a formatted triage summary to the terminal."""
    if not result.matched:
        print(f"\n{SEPARATOR}\n  {result.explanation}\n{SEPARATOR}")
        return
    severity_colours = {
        "critical": "\033[91m",   # red
        "moderate": "\033[93m",   # yellow
        "low":      "\033[92m",   # green
    }
    reset = "\033[0m"
    colour = severity_colours.get(result.severity or "", "")

    print(f"\n{SEPARATOR}")
    print("  TRIAGE RESULT")
    print(f"  Possible  : {result.disease_name}")
    print(f"  Severity  : {colour}{(result.severity or '').upper()}{reset}")
    print(f"  Match     : {STRENGTH_LABELS[result.confidence]}  (rule score {result.score:.0f}, not a probability)")
    print(f"  Symptoms  : {', '.join(result.matched_symptoms)}")
    if result.alternatives:
        print(f"  Also fits : {', '.join(a['name'] for a in result.alternatives)}")
    if result.vet_referral:
        print("  \033[91m⚠  VET REFERRAL REQUIRED\033[0m")
    print(SEPARATOR)


# ─────────────────────────────────────────────
# Core pipeline
# ─────────────────────────────────────────────

def run_pipeline(
    query: str,
    session_id: str,
    logbook: Logbook,
) -> str:
    """
    Run one consultation in the terminal, using the same pipeline as app.py.

    Returns the AI advisory, or an empty string when none was available.
    """
    def on_triage(result: TriageResult) -> None:
        print_triage_result(result)
        print("\n\033[1mAgroPulse AI:\033[0m\n")

    result = run_analysis(
        query, session_id, logbook,
        on_triage=on_triage,
        on_token=lambda token: print(token, end="", flush=True),
    )

    if result["llm_failed"]:
        print(f"\n  No AI advisory: {result['llm_error']}")
        print("  The rule-based result above still applies.")
        if result["first_aid"]:
            print(f"\n  First steps listed for {result['disease_name']}: {result['first_aid']}")
            print("  Give medicines only after a veterinarian has confirmed the disease and the dose.")
        if result["when_to_call_vet"]:
            print(f"  Veterinarian: {result['when_to_call_vet']}")
    elif result["ai_truncated"]:
        print("\n  (The advisory reached its length limit.)")

    print(f"\n\n{SEPARATOR}")
    if result["rag_sources"]:
        print("  Sources consulted:")
        for source in result["rag_sources"]:
            print(f"  - {source}")
    print(f"\n  Response time: {result['response_ms']}ms")
    print(SEPARATOR)
    print(f"  {result['log_error']}" if result["log_error"] else f"  Log entry saved (ID: {result['log_id']})")
    return result["ai_response"]


# ─────────────────────────────────────────────
# Interactive REPL
# ─────────────────────────────────────────────

HELP_TEXT = """
Commands:
  /log      — show the 5 most recent logbook entries
  /stats    — show session statistics
  /clear    — clear the terminal
  /help     — show this message
  /quit     — exit AgroPulse AI
  (anything else is sent to the AI as a query)
"""

def show_recent_log(logbook: Logbook, n: int = 5) -> None:
    """Print the n most recent logbook entries."""
    entries = logbook.get_recent(n)
    if not entries:
        print("  No entries in logbook yet.")
        return

    print(f"\n  Last {len(entries)} logbook entries:")
    print(f"  {'ID':>4}  {'Timestamp':<20}  {'Disease':<25}  {'Conf':<8}  {'ms':>6}")
    print("  " + "─" * 70)
    for e in entries:
        print(
            f"  {e['id']:>4}  {e['timestamp']:<20}  "
            f"{(e['disease_hit'] or 'No match'):<25}  "
            f"{(e['triage_conf'] or '-'):<8}  "
            f"{(e['response_ms'] or 0):>6}"
        )


def interactive_loop(logbook: Logbook, session_id: str) -> None:
    """Run the interactive REPL until the user types /quit."""
    print("\nType your question below. Type /help for commands, /quit to exit.\n")

    while True:
        try:
            user_input = input("\033[94mFarmer:\033[0m ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n\nExiting AgroPulse AI. Goodbye.")
            break

        if not user_input:
            continue

        if user_input.lower() in ("/quit", "/exit", "quit", "exit"):
            print("\nExiting AgroPulse AI. Goodbye.")
            break

        if user_input.lower() == "/help":
            print(HELP_TEXT)
            continue

        if user_input.lower() == "/log":
            show_recent_log(logbook)
            continue

        if user_input.lower() == "/stats":
            stats = logbook.get_stats()
            print(f"\n  Total queries  : {stats['total_queries']}")
            print(f"  Triage hits    : {stats['triage_hits']}")
            print(f"  Vet referrals  : {stats['vet_referrals']}")
            if stats["disease_breakdown"]:
                print("  Disease breakdown:")
                for disease, count in stats["disease_breakdown"].items():
                    print(f"    {disease}: {count}")
            continue

        if user_input.lower() == "/clear":
            print("\033c", end="")
            print_banner()
            continue

        run_pipeline(user_input, session_id, logbook)


# ─────────────────────────────────────────────
# Demo mode
# ─────────────────────────────────────────────

DEMO_QUERIES = [
    "My chickens are gasping for air and some have twisted necks. About 10 died this morning.",
    "The chicks have watery diarrhoea and they huddle together picking at their vents.",
    "I found blood in the droppings of my 3-week-old chicks and their combs are pale.",
]


def demo_mode(logbook: Logbook, session_id: str) -> None:
    """Run 3 preset demo queries non-interactively."""
    print("\n\033[1mDEMO MODE — Running 3 preset queries\033[0m\n")

    for i, query in enumerate(DEMO_QUERIES, start=1):
        print(f"\n{'═' * 56}")
        print(f"  DEMO QUERY {i}/{len(DEMO_QUERIES)}")
        print(f"{'═' * 56}")
        print(f"\n\033[94mFarmer:\033[0m {query}\n")
        run_pipeline(query, session_id, logbook)
        time.sleep(1)

    print(f"\n{'═' * 56}")
    print("DEMO COMPLETE")
    show_recent_log(logbook, n=3)
    stats = logbook.get_stats()
    print(f"\n  Total queries saved to logbook: {stats['total_queries']}")
    print(f"{'═' * 56}\n")


# ─────────────────────────────────────────────
# Startup checks
# ─────────────────────────────────────────────

def startup_checks() -> ServiceStatus:
    """Report the optional AI services. Rule-based triage works without them."""
    print("  Checking components (the first start loads the model and can take minutes)...")
    status = check_services()
    for name, ready, message in (
        ("Knowledge search", status.rag_ready, status.rag_message),
        ("Ollama (phi3:mini)", status.llm_ready, status.llm_message),
    ):
        print(f"  {name:<30} [{'OK' if ready else 'UNAVAILABLE'}]")
        if message:
            print(f"      {message}")
    return status


# ─────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="AgroPulse AI — Offline Poultry Advisory System"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run 3 preset demo queries and exit.",
    )
    args = parser.parse_args()

    print_banner()
    print(f"  Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

    if startup_checks().all_ready:
        print("\n  All checks passed. Ready.\n")
    else:
        print("\n  Continuing with the parts that work.\n")

    # Initialise logbook and session
    logbook    = Logbook()
    session_id = logbook.start_session()
    logger.info(f"Session started: {session_id}")

    try:
        if args.demo:
            demo_mode(logbook, session_id)
        else:
            interactive_loop(logbook, session_id)
    finally:
        logbook.end_session(session_id)
        logger.info(f"Session ended: {session_id}")


if __name__ == "__main__":
    main()