

from __future__ import annotations
from html import escape
from typing import Any
import streamlit as st


# ── Hero ──────────────────────────────────────────────────────────

def render_hero() -> None:
    st.markdown("""
    <div class="ap-hero">
        <div class="ap-hero-left">
            <p class="tagline">Offline Poultry Intelligence System</p>
            <h1>AgroPulse AI</h1>
            <p class="description">
                AI-powered poultry disease decision support for African farmers.
                Runs offline, with a knowledge base that cites FAO, OIE, NVRI and Merck.
            </p>
        </div>
        <div class="ap-hero-badges">
            <span class="badge-pill">Offline AI</span>
            <span class="badge-pill">Local LLM</span>
            <span class="badge-pill blue">RAG Enabled</span>
            <span class="badge-pill blue">Decision Support</span>
        </div>
    </div>
    """, unsafe_allow_html=True)


def section_header(title: str) -> None:
    st.markdown(
        f'<div class="section-header">{escape(title)}</div>',
        unsafe_allow_html=True,
    )


# ── Dashboard Cards ───────────────────────────────────────────────

def dash_card(
    icon: str,
    label: str,
    value: str,
    desc: str = "",
    value_class: str = "",
) -> None:
    desc_html = f'<div class="card-desc">{escape(desc)}</div>' if desc else ""
    st.markdown(f"""
    <div class="dash-card">
        <span class="card-icon">{icon}</span>
        <div class="card-label">{escape(label)}</div>
        <div class="card-value {value_class}">{escape(value)}</div>
        {desc_html}
    </div>
    """, unsafe_allow_html=True)


# ── Severity ──────────────────────────────────────────────────────

def sev_badge(severity: str) -> str:
    s   = (severity or "unknown").lower()
    cls = {"critical": "sev-critical", "moderate": "sev-moderate",
           "low": "sev-low"}.get(s, "sev-unknown")
    return f'<span class="sev-badge {cls}">{escape(s.upper())}</span>'


# ── Match strength ────────────────────────────────────────────────

MATCH_LABELS = {"high": "Strong", "medium": "Moderate", "low": "Weak"}


def render_confidence(confidence: str, score: float) -> None:
    """
    Show how well the reported signs fit, as a word and a bar.

    The score is a sum of rule weights. It has never been calibrated against
    confirmed cases, so it is not shown as a percentage.
    """
    width    = {"high": 100, "medium": 66, "low": 33}.get(confidence, 0)     # Follows the word, not the score
    label    = MATCH_LABELS.get(confidence, "No match")
    fill_cls = {"high": "high", "medium": "moderate", "low": "low"}.get(confidence, "low")
    st.markdown(f"""
    <div class="assessment-card info">
        <div class="ac-label">Symptom Match Strength</div>
        <div class="conf-container">
            <div class="conf-row">
                <span class="conf-label">{label}</span>
                <span class="conf-pct">Rule score {score:.0f}</span>
            </div>
            <div class="conf-track">
                <div class="conf-fill {fill_cls}" style="width:{width}%"></div>
            </div>
        </div>
        <div class="ac-body" style="font-size:0.78rem;color:var(--text-500);">
            How closely your description fits the listed signs. This is not the probability of the disease.
        </div>
    </div>
    """, unsafe_allow_html=True)


def render_alternatives(alternatives: list[dict[str, Any]], ambiguous: bool) -> None:
    if not alternatives:
        return
    names = "<br>".join(
        f'{escape(a["name"])} <span style="font-weight:400;font-size:0.8rem;">{escape(", ".join(a.get("signs") or []))}</span>'
        for a in alternatives)
    note  = ("These fit almost as well. The signs described cannot tell them apart, so a veterinarian needs to."
             if ambiguous else "These share some of the reported signs.")
    st.markdown(
        f'<div class="assessment-card {"moderate" if ambiguous else "info"}">'
        f'<div class="ac-label">Other Conditions to Consider</div>'
        f'<div class="ac-value" style="font-size:0.95rem;">{names}</div>'
        f'<div class="ac-body" style="font-size:0.8rem;">{note}</div></div>',
        unsafe_allow_html=True,
    )


# ── Assessment Cards ──────────────────────────────────────────────

def assessment_card(
    label: str,
    value: str = "",
    body: str = "",
    card_class: str = "info",
) -> None:
    value_html = f'<div class="ac-value">{escape(value)}</div>' if value else ""
    body_html  = f'<div class="ac-body">{escape(body)}</div>'   if body  else ""
    st.markdown(f"""
    <div class="assessment-card {card_class}">
        <div class="ac-label">{escape(label)}</div>
        {value_html}{body_html}
    </div>
    """, unsafe_allow_html=True)


# ── Symptom Tags ──────────────────────────────────────────────────

def render_symptoms(symptoms: list[str], denied: list[str] | None = None) -> None:
    denied_html = (
        f'<div class="ac-body" style="font-size:0.8rem;color:var(--text-500);margin-top:0.4rem;">'
        f'Reported as absent: {escape(", ".join(denied))}</div>' if denied else ""
    )
    if symptoms:
        content = '<div style="margin-top:0.4rem;line-height:2;">' + "".join(
            f'<span class="symptom-tag">&#10003; {escape(s)}</span>' for s in symptoms
        ) + "</div>"
    else:
        content = (
            '<div class="ac-body" style="color:var(--text-500);font-style:italic;">'
            'No listed signs were recognised. Provide more detail for better results.</div>'
        )
    st.markdown(
        f'<div class="assessment-card info"><div class="ac-label">Recognised Symptoms</div>'
        f'{content}{denied_html}</div>',
        unsafe_allow_html=True,
    )


# ── Emergency Alert ───────────────────────────────────────────────

def render_emergency_alert(disease_name: str) -> None:
    st.markdown(f"""
    <div class="emergency-alert">
        <div class="ea-title">Possible Critical Condition</div>
        <div class="ea-body">
            The signs fit <strong>{escape(disease_name)}</strong>, a critical condition. This is not a confirmed diagnosis.<br>
            Act now as a precaution, to protect the flock.<br><br>
            1. Isolate all affected birds from the healthy flock now.<br>
            2. Restrict all movement in and out of the farm.<br>
            3. Do not handle dead birds without protective equipment.<br>
            4. Contact a licensed veterinarian immediately.
        </div>
    </div>
    """, unsafe_allow_html=True)


# ── Vet Alert ─────────────────────────────────────────────────────

def render_vet_alert(when_to_call: str = "") -> None:
    detail = f"<br><br>{escape(when_to_call)}" if when_to_call else ""
    st.markdown(f"""
    <div class="vet-alert">
        <strong>Veterinary Referral Required</strong><br>
        These signs warrant professional veterinary assessment.
        Do not administer treatment without veterinary confirmation.{detail}
    </div>
    """, unsafe_allow_html=True)


# ── Action Plan ───────────────────────────────────────────────────

TREATMENT_NOTE = "Give medicines only after a veterinarian has confirmed the disease and the dose."


def render_action_plan(actions: list[str], disease: str = "") -> None:
    if not actions:
        return
    items = "".join(
        f'<div class="action-item">'
        f'<span class="action-num">{i+1}</span>'
        f'<span>{escape(a)}</span></div>'
        for i, a in enumerate(actions)
    )
    st.markdown(f"""
    <div class="action-plan">
        <div class="ac-label" style="margin-bottom:0.6rem;">First Steps Listed for {escape(disease or "This Condition")}</div>
        {items}
        <div class="ac-body" style="margin-top:0.6rem;font-size:0.8rem;font-weight:600;">{TREATMENT_NOTE}</div>
    </div>
    """, unsafe_allow_html=True)


# ── Evidence Panel ────────────────────────────────────────────────

def render_evidence_sources(sources: list[str]) -> None:
    """List the references named by the retrieved passages, without ranking them."""
    if not sources:
        return

    known = {
        "FAO":   ("FAO Animal Health Manual", "UN Food & Agriculture Org"),
        "OIE":   ("OIE Terrestrial Manual",   "World Organisation for Animal Health"),
        "NVRI":  ("NVRI Nigeria Guidelines",  "National Veterinary Research Institute"),
        "Merck": ("Merck Veterinary Manual",  "Merck & Co. (11th Ed.)"),
    }
    entries: dict[str, str] = {}
    for src in sources:
        hits = [known[key] for key in known if key in src]
        for title, publisher in hits or [(src.split(",")[0].strip()[:45], "Local document")]:
            entries.setdefault(title, publisher)

    cards = "".join(
        f'<div class="source-card"><span class="src-icon">📄</span><div>'
        f'<div class="src-title">{escape(title)}</div><div class="src-meta">{escape(publisher)}</div></div>'
        f'<div class="src-conf">Cited</div></div>'
        for title, publisher in entries.items()
    )
    st.markdown(
        f'<div class="evidence-card"><div class="ev-label">References Named by the Retrieved Passages</div>{cards}</div>',
        unsafe_allow_html=True,
    )

def render_reasoning(explanation: str) -> None:
    if not explanation:
        return
    st.markdown(f"""
    <div class="evidence-card">
        <div class="ev-label">Reasoning</div>
        <div class="reasoning-box">{escape(explanation)}</div>
    </div>
    """, unsafe_allow_html=True)


def render_history_table(entries: list[dict[str, Any]]) -> None:
    if not entries:
        st.markdown(
            '<div style="padding:1rem;color:var(--text-500);font-size:0.82rem;text-align:center;">No consultations recorded yet.</div>',
            unsafe_allow_html=True,
        )
        return

    header = '<div class="hist-wrap"><div class="hist-row"><span>Date &amp; Time</span><span>Disease</span><span>Severity</span><span>Match</span><span>Time</span></div>'
    
    body = ""
    for e in entries:
        disease  = e.get("disease_hit") or "No match"
        severity = (e.get("severity") or "").lower()
        conf     = MATCH_LABELS.get(e.get("triage_conf"), "—")
        ts       = e.get("timestamp") or "—"
        ms       = e.get("response_ms")
        time_s   = f"{ms/1000:.0f}s" if ms else "—"
        
        css = {"critical": "sev-critical", "moderate": "sev-moderate", "low": "sev-low"}.get(severity, "sev-unknown")
        badge = f'<span class="sev-badge {css}">{escape(severity.upper())}</span>' if severity else "—"
        
        body += f'<div class="hist-row"><span>{escape(ts)}</span><span>{escape(disease)}</span><span>{badge}</span><span>{conf}</span><span>{time_s}</span></div>'

    st.markdown(header + body + "</div>", unsafe_allow_html=True)
# ── Stats ─────────────────────────────────────────────────────────

def render_stat(value: str, label: str) -> None:
    st.markdown(f"""
    <div class="stat-block">
        <div class="stat-val">{escape(value)}</div>
        <div class="stat-lbl">{escape(label)}</div>
    </div>
    """, unsafe_allow_html=True)


# ── Empty Assessment ──────────────────────────────────────────────

def render_empty_assessment() -> None:
    st.markdown("""
    <div class="empty-state">
        <span class="es-icon">🔬</span>
        <div class="es-title">No Assessment Yet</div>
        <div class="es-body">
            Describe your observations in the consultation panel<br>
            and click <strong>Analyze Case</strong> to begin.
        </div>
    </div>
    """, unsafe_allow_html=True)


# ── AI Response ───────────────────────────────────────────────────

def render_ai_response(text: str) -> None:
    if not text:
        return
    formatted = escape(text).replace("\n", "<br>")
    st.markdown(f"""
    <div class="ai-response">
        <div class="ai-label">AI Detailed Advisory</div>
        {formatted}
        <div style="margin-top:0.75rem;font-size:0.78rem;color:var(--text-500);">
            Written by a local AI model and not checked by a veterinarian. {TREATMENT_NOTE}
        </div>
    </div>
    """, unsafe_allow_html=True)


# ── Timing Footer ─────────────────────────────────────────────────

def render_timing(triage_ms: int, rag_ms: int, llm_ms: int,
                  total_ms: int, log_id: int) -> None:
    st.markdown(
        f'<div class="timing-footer">'
        f'Triage: {triage_ms}ms &nbsp;|&nbsp; '
        f'RAG: {rag_ms}ms &nbsp;|&nbsp; '
        f'LLM: {llm_ms/1000:.1f}s &nbsp;|&nbsp; '
        f'Total: {total_ms/1000:.1f}s &nbsp;|&nbsp; '
        f'Log ID: {log_id}'
        f'</div>',
        unsafe_allow_html=True,
    )