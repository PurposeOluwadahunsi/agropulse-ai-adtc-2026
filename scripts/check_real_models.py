"""
Check this computer with the real models, not the stand-ins used by the tests.

    python scripts/check_real_models.py                 # knowledge search and Phi-3 Mini
    python scripts/check_real_models.py --wav file.wav  # also transcribe a recording
    python scripts/check_real_models.py --microphone    # also record 8 seconds and speak

Uses a temporary database, so your farm records are not touched. Each AI answer
can take several minutes on a laptop.
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import db.migrations as migrations  # noqa: E402

failures: list[str] = []


def report(name: str, ok: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{': ' + detail if detail else ''}", flush=True)
    if not ok:
        failures.append(name)
    return ok


def check_retrieval() -> None:
    from core.rag import retrieve
    from ui.demo import DEMO_CASES
    for case in DEMO_CASES:
        found = [c["disease_name"] for c in retrieve(case["query"], k=2)]
        report(f"Knowledge search, {case['title']}", case["title"] in found, ", ".join(found))


def check_consultation(cases: int) -> None:
    from core.llm import remove_doses
    from core.logbook import Logbook
    from ui.demo import DEMO_CASES
    from ui.pipeline import run_analysis
    from ui.reports import generate_pdf_report

    lb = Logbook()
    session = lb.start_session()
    for case in DEMO_CASES[:cases]:
        start  = time.perf_counter()
        result = run_analysis(case["query"], session, lb)
        took   = time.perf_counter() - start
        answer = result["ai_response"]
        ok = report(f"Phi-3 Mini, {case['title']}", not result["llm_failed"],
                    result["llm_error"] or f"{len(answer.split())} words in {took:.0f}s"
                    + (", reached its length limit" if result["ai_truncated"] else ""))
        if ok:
            print("-" * 60 + f"\n{answer}\n" + "-" * 60)
            report("  Names the possible disease", case["title"].split()[0].lower() in answer.lower())
            claimed = re.search(r"\d\s*%\s*(?:chance|probab|likel|confiden|certain|sure|accura)", answer, re.I)
            report("  Claims no probability", not claimed)
            report("  Recommends a veterinarian", "veterinar" in answer.lower() or " vet" in answer.lower())
            report("  States no medicine dose", remove_doses(answer) == answer)
            report("  Does not quote its instructions", "(rule" not in answer.lower())
        report("  PDF report", generate_pdf_report(result).startswith(b"%PDF"))
    report("Consultations saved", lb.get_stats()["total_queries"] == cases)


def check_speech(wav: str | None, expect: list[str], microphone: bool) -> None:
    from voice import stt, tts
    problem = stt.check_ready() if microphone else None
    if problem:
        report("Voice requirements", False, problem)
        return
    if wav:
        text = stt.transcribe(wav)
        report("Whisper transcription", bool(text) and all(w.lower() in text.lower() for w in expect), repr(text))
    if microphone:
        input("Press Enter, then speak for 8 seconds: ")
        text, error = stt.record_and_transcribe(8)
        report("Microphone", not error, error or repr(text))
        error = tts.speak("AgroPulse voice output works.")
        report("Speaker (did you hear it?)", not error, error or "")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check this computer with the real models.")
    parser.add_argument("--cases", type=int, default=2, help="how many demo cases Phi-3 Mini answers (0 to 6)")
    parser.add_argument("--wav", help="a recording to transcribe")
    parser.add_argument("--expect", nargs="*", default=[], help="words that must appear in the transcription")
    parser.add_argument("--microphone", action="store_true", help="record and play real sound")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        migrations.DB_PATH = Path(folder) / "check.db"
        migrations.run_migrations()

        from ui.pipeline import check_services
        status = check_services()
        if report("Knowledge index", status.rag_ready, status.rag_message):
            check_retrieval()
        if args.cases and report("Ollama and phi3:mini", status.llm_ready, status.llm_message):
            check_consultation(args.cases)
        if args.wav or args.microphone:
            check_speech(args.wav, args.expect, args.microphone)

    print(f"\n{len(failures)} check(s) failed." if failures else "\nAll checks passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
