"""PDF report export using reportlab."""
from __future__ import annotations

import io
import logging
import re
import unicodedata
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Used only for text the standard PDF fonts cannot show, such as Yoruba and Hausa.
FONT_PATH = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "DejaVuSans.ttf"
FONT_NAME = "DejaVuSans"

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


def clean(value: Any) -> str:
    """Plain text without characters that a PDF or XML cannot hold."""
    text = unicodedata.normalize("NFC", "" if value is None else str(value))
    return _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n")).strip()


def _needs_unicode_font(text: str) -> bool:
    try:
        text.encode("cp1252")
        return False
    except UnicodeEncodeError:
        return True


def _register_unicode_font() -> bool:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if FONT_NAME in pdfmetrics.getRegisteredFontNames():
        return True
    try:
        pdfmetrics.registerFont(TTFont(FONT_NAME, str(FONT_PATH)))
        return True
    except Exception:
        logger.warning("Unicode font not available; some letters may be missing from the PDF")
        return False


def generate_pdf_report(result: dict[str, Any]) -> bytes:
    """
    Generate a professional PDF consultation report.
    Returns PDF bytes ready for st.download_button.

    Every value passes through text(), which is the only place where a string
    becomes a Paragraph. It always escapes, so callers must pass plain text.
    """
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError as exc:
        raise RuntimeError("reportlab is not installed. Run: pip install reportlab") from exc

    from ui.components import MATCH_LABELS, TREATMENT_NOTE
    from ui.risk import compute_risk_score

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=2*cm, bottomMargin=2*cm, leftMargin=2*cm, rightMargin=2*cm,
                            title="AgroPulse AI consultation report", author="AgroPulse AI")

    GREEN  = colors.HexColor("#1A3C2E")
    DGREEN = colors.HexColor("#2D6A4F")
    LGREY  = colors.HexColor("#F8F6F1")
    BORDER = colors.HexColor("#E5E7EB")

    STYLES = {
        "h1":    dict(fontSize=20, leading=24, textColor=GREEN, spaceAfter=4, fontName="Helvetica-Bold"),
        "h2":    dict(fontSize=11, leading=14, textColor=DGREEN, spaceAfter=3, fontName="Helvetica-Bold", spaceBefore=10, keepWithNext=1),
        "body":  dict(fontSize=9, leading=14, textColor=colors.HexColor("#374151"), spaceAfter=3),
        "small": dict(fontSize=8, leading=11, textColor=colors.HexColor("#6B7280"), spaceAfter=2),
        "key":   dict(fontSize=9, leading=12, textColor=colors.HexColor("#6B7280"), fontName="Helvetica-Bold"),
        "value": dict(fontSize=9, leading=12, textColor=colors.HexColor("#111827")),
    }

    def text(value: Any, style: str) -> Paragraph:
        plain   = clean(value) or "—"
        options = dict(STYLES[style])
        if _needs_unicode_font(plain) and _register_unicode_font():
            options["fontName"] = FONT_NAME
        return Paragraph(escape(plain).replace("\n", "<br/>"), ParagraphStyle(style, **options))

    def paragraphs(value: Any, style: str = "body") -> list[Any]:
        """One Paragraph per line, so long text breaks cleanly across pages."""
        lines = [line for line in clean(value).split("\n") if line.strip()]
        return [text(line, style) for line in lines] or [text("—", style)]

    def rule() -> HRFlowable:
        return HRFlowable(width="100%", thickness=0.5, color=BORDER, spaceAfter=8, spaceBefore=4)

    def section(title: str, *content: Any) -> list[Any]:
        return [text(title, "h2"), *content, rule()]

    def joined(values: Any, empty: str) -> str:
        return ", ".join(clean(v) for v in values or [] if clean(v)) or empty

    severity = (clean(result.get("severity")) or "unknown").upper()
    disease  = clean(result.get("disease_name")) or "No match"
    strength = MATCH_LABELS.get(result.get("confidence") or "none", "No match")
    vet      = bool(result.get("vet_referral"))

    # Header
    story: list[Any] = [text("AgroPulse AI", "h1"), Spacer(1, 6), rule()]

    # Meta table
    meta = [
        ("Report Date", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("Consultation ID", f"Log #{result.get('log_id') or '—'}"),
        ("Severity", severity),
        ("Symptom Match", f"{strength} (rule-based, not a probability)"),
        ("Veterinary Referral", "Required" if vet else "Advised"),
    ]
    table = Table([[text(k, "key"), text(v, "value")] for k, v in meta], colWidths=[4*cm, 13*cm])
    table.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [LGREY, colors.white]),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER), ("GRID", (0, 0), (-1, -1), 0.25, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story += [table, Spacer(1, 8)]

    # Possible disease
    possible = [text(f"{disease} — Severity: {severity}", "body")]
    others   = "; ".join(
        clean(a.get("name")) + (f" ({joined(a['signs'], '')})" if a.get("signs") else "")
        for a in result.get("alternatives") or [] if clean(a.get("name")))
    if others:
        possible.append(text(f"Other conditions to consider: {others}", "body"))
    if result.get("ambiguous"):
        possible.append(text("The reported signs do not separate these conditions. A veterinarian needs to distinguish them.", "body"))
    story += section("Possible Disease", *possible)

    # Symptoms
    signs = [*paragraphs(result.get("query")),
             text(f"Recognised signs: {joined(result.get('matched_symptoms'), 'None')}", "small")]
    if result.get("denied_symptoms"):
        signs.append(text(f"Reported as absent: {joined(result['denied_symptoms'], 'None')}", "small"))
    story += section("Reported Symptoms", *signs)

    # AI assessment, in full
    if clean(result.get("ai_response")):
        advisory = paragraphs(result["ai_response"])
        if result.get("ai_truncated"):
            advisory.append(text("The AI model reached its length limit, so the last section may be missing.", "small"))
        advisory.append(text(f"Written by a local AI model. Not checked by a veterinarian. {TREATMENT_NOTE}", "small"))
    else:
        advisory = [text("No AI advisory was available for this consultation. The rest of this report comes from fixed rules.", "body")]
    story += section("AI Assessment", *advisory)

    # Farm risk
    risk   = compute_risk_score(result)
    story += section(f"Farm Risk Priority Score {risk['score']}/100 ({risk['level']})",
                     *[text(reason, "body") for reason in risk["reasons"]])

    if clean(result.get("first_aid")):
        story += section(f"First Steps Listed for {disease}", *paragraphs(result["first_aid"]), text(TREATMENT_NOTE, "body"))

    measures = [m for m in result.get("biosecurity") or [] if clean(m)]
    if measures:
        story += section("Biosecurity Measures", *[text(f"• {clean(m)}", "body") for m in measures])

    advice = clean(result.get("when_to_call_vet")) or (
        "Consult a veterinarian immediately." if vet else "Veterinary consultation is recommended.")
    story += section("Veterinary Recommendation", *paragraphs(advice))

    story += section("Knowledge Sources", text(joined(result.get("rag_sources"), "Built-in rules (vetdb.json)"), "body"))

    # Disclaimer
    story += [
        text("Responsible AI Disclaimer", "h2"),
        text("AgroPulse AI is a decision-support tool only. This report does not constitute a confirmed veterinary diagnosis. "
             "It describes possible conditions, based on reported symptoms, fixed matching rules and an AI-written summary. "
             "The knowledge base cites FAO, OIE, NVRI and Merck, but this report has not been checked by those bodies or by a "
             "veterinarian. A licensed veterinarian must be consulted before administering any treatment.", "body"),
        Spacer(1, 8),
        text("Generated by AgroPulse AI", "small"),
    ]

    doc.build(story)
    return buf.getvalue()
