"""

Rule-based symptom triage engine for AgroPulse AI.

Improvements over Sprint 2:
    - Distinguishing symptom bonuses (high-specificity symptoms score higher)
    - Alias matching (local names, abbreviations)
    - Confidence explanation (why a disease was selected)
    - Severity pulled directly from vetdb.json
    - Other diseases that fit are reported, and close calls are marked ambiguous
    - Negation and natural word order handled by core/symptom_matching.py
    - Same external interface fully backward compatible
"""

from __future__ import annotations

import json
import logging
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.symptom_matching import (
    ParsedText, build_vocabulary, compile_phrase, find, mentions_alias, parse,
    reports_many_or_sudden_deaths, variants,
)

logger = logging.getLogger(__name__)

VETDB_PATH           = Path(__file__).parent.parent / "knowledge" / "vetdb.json"
CONFIDENCE_THRESHOLD = 4
DISTINGUISHING_BONUS = 3   # Extra weight for distinguishing symptoms
ALIAS_SCORE          = 3   # Naming a disease, counted once per disease
KEYWORD_SCORE        = 2
CLOSE_CALL_RATIO     = 0.6 # Another disease scoring this share of the best is a real alternative

# These describe a healthy flock. They support Egg Drop Syndrome once an abnormal
# sign is reported, but must never suggest a disease by themselves.
SUPPORTING_ONLY = {
    "no mortality", "no respiratory signs",
    "flock otherwise appears healthy", "normal bird health otherwise",
}

# Shown in place of "confidence": these are rule-based scores, not probabilities.
STRENGTH_LABELS = {"high": "Strong", "medium": "Moderate", "low": "Weak", "none": "None"}

DEATHS_REFERRAL = (
    "Sudden deaths or several deaths need prompt veterinary assessment, even when "
    "the signs do not point to one disease. Contact a veterinarian now."
)


@dataclass
class TriageResult:
    """
    Result from the triage engine.

    Fields are identical to Sprint 2 plus:
        explanation     - human-readable string explaining the match
        runner_up       - second-best disease name (or None)
        runner_up_score - score of the runner-up
        alternatives    - every other disease that reached the threshold
        ambiguous       - True when an alternative scores close to the best match
        denied_symptoms - signs the farmer said are absent
        named_diseases  - diseases mentioned by name
        biosecurity     - list of biosecurity actions from vetdb
        when_to_call_vet - veterinary intervention guidance string
    """
    matched:           bool        = False
    disease_name:      str | None  = None
    disease_id:        str | None  = None
    severity:          str | None  = None
    score:             float       = 0.0
    matched_symptoms:  list[str]   = field(default_factory=list)
    distinguishing_matched: list[str] = field(default_factory=list)
    first_aid:         str         = ""
    treatment:         str         = ""
    prevention:        str         = ""
    biosecurity:       list[str]   = field(default_factory=list)
    when_to_call_vet:  str         = ""
    vet_referral:      bool        = False
    sources:           list[str]   = field(default_factory=list)
    confidence:        str         = "none"
    explanation:       str         = ""
    runner_up:         str | None  = None
    runner_up_score:   float       = 0.0
    alternatives:      list[dict[str, Any]] = field(default_factory=list)
    ambiguous:         bool        = False
    denied_symptoms:   list[str]   = field(default_factory=list)
    named_diseases:    list[str]   = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "matched":               self.matched,
            "disease_name":          self.disease_name,
            "disease_id":            self.disease_id,
            "severity":              self.severity,
            "score":                 self.score,
            "matched_symptoms":      self.matched_symptoms,
            "distinguishing_matched": self.distinguishing_matched,
            "first_aid":             self.first_aid,
            "treatment":             self.treatment,
            "prevention":            self.prevention,
            "biosecurity":           self.biosecurity,
            "when_to_call_vet":      self.when_to_call_vet,
            "vet_referral":          self.vet_referral,
            "sources":               self.sources,
            "confidence":            self.confidence,
            "explanation":           self.explanation,
            "runner_up":             self.runner_up,
            "runner_up_score":       self.runner_up_score,
            "alternatives":          self.alternatives,
            "ambiguous":             self.ambiguous,
            "denied_symptoms":       self.denied_symptoms,
            "named_diseases":        self.named_diseases,
        }


class TriageEngine:
    """
    Loads vetdb.json once and provides fast weighted symptom matching.
    Instantiate once at application startup.
    """

    def __init__(self) -> None:
        self._diseases: list[dict[str, Any]] = []
        self._load_rules()

    def _load_rules(self) -> None:
        if not VETDB_PATH.exists():
            raise FileNotFoundError(
                f"vetdb.json not found at {VETDB_PATH}."
            )
        with open(VETDB_PATH, encoding="utf-8") as f:
            db = json.load(f)
        self._diseases = db.get("diseases", [])
        if not self._diseases:
            raise ValueError("vetdb.json contains no disease entries.")
        phrases = [
            phrase for d in self._diseases
            for key in ("symptoms", "distinguishing_symptoms", "confidence_keywords")
            for phrase in d.get(key, [])
        ]
        self._vocabulary = build_vocabulary(phrases)
        logger.info(f"TriageEngine loaded {len(self._diseases)} disease rules.")

    @staticmethod
    def _normalise(text: str) -> str:
        text = re.sub(r"[^\w\s]", " ", text.lower())
        return re.sub(r"\s+", " ", text).strip()

    def _score_disease(
        self,
        text: ParsedText,
        disease: dict[str, Any],
    ) -> tuple[float, list[str], list[str], list[str]]:
        """
        Score a disease against the parsed text.

        Returns:
            (score, matched, distinguishing_matched, denied)

        Two phrases that reduce to the same words are one observation, so they
        count once. Keywords repeat a disease name in places; the name is
        already scored as an alias.
        """
        weights        = disease.get("symptom_weights", {})
        distinguishing = {self._normalise(d) for d in disease.get("distinguishing_symptoms", [])}
        aliases        = disease.get("aliases", [])

        score = 0.0
        matched:      list[str] = []
        dist_matched: list[str] = []
        supporting:   list[tuple[str, float]] = []
        denied:       list[str] = []
        counted:      set[frozenset[str]] = set()

        def value(symptom: str) -> float:
            bonus = DISTINGUISHING_BONUS if self._normalise(symptom) in distinguishing else 0
            return weights.get(symptom, 1) + bonus

        # Heaviest first, so the better of two equivalent phrases is the one counted
        for symptom in sorted(disease.get("symptoms", []), key=value, reverse=True):
            words = frozenset(compile_phrase(symptom).words)
            if words in counted:
                continue
            states = {find(phrase, text) for phrase in variants(symptom)}
            if "present" in states:
                counted.add(words)
                if symptom in SUPPORTING_ONLY:
                    supporting.append((symptom, value(symptom)))
                    continue
                score += value(symptom)
                matched.append(symptom)
                if self._normalise(symptom) in distinguishing:
                    dist_matched.append(symptom)
            elif "denied" in states:
                denied.append(symptom)

        names = {self._normalise(a) for a in aliases}
        counted_keywords: set[frozenset[str]] = set()
        keyword_hits = 0
        for keyword in disease.get("confidence_keywords", []):
            phrase = compile_phrase(keyword)
            words  = frozenset(phrase.words)
            if self._normalise(keyword) in names or words in counted_keywords:
                continue
            if find(phrase, text) == "present":
                counted_keywords.add(words)
                keyword_hits += 1
        score += KEYWORD_SCORE * keyword_hits

        # A name or a healthy flock is not evidence of disease on its own
        if matched or keyword_hits:
            for symptom, points in supporting:
                score += points
                matched.append(symptom)
            named = next((a for a in aliases if mentions_alias(a, text.raw)), None)
            if named:
                score += ALIAS_SCORE
                matched.append(f"alias:{named}")

        return score, matched, dist_matched, denied

    def _build_explanation(
        self,
        disease: dict[str, Any],
        matched: list[str],
        dist_matched: list[str],
        score: float,
        confidence: str,
        alternatives: list[dict[str, Any]],
        ambiguous: bool,
        denied: list[str],
    ) -> str:
        """Build a human-readable explanation of why this disease was selected."""
        parts = []

        clean_matched = [s for s in matched if not s.startswith("alias:")]
        aliases_hit   = [s.replace("alias:", "") for s in matched if s.startswith("alias:")]

        if clean_matched:
            parts.append(
                f"The following reported symptoms match {disease['name']}: "
                f"{', '.join(clean_matched)}."
            )
        if dist_matched:
            parts.append(
                f"Particularly significant indicators include: "
                f"{', '.join(dist_matched)}, these are distinguishing symptoms "
                f"listed for {disease['name']}."
            )
        if aliases_hit:
            parts.append(f"Disease name recognised: {', '.join(aliases_hit)}.")

        if len(clean_matched) < 2:
            parts.append("Very few signs support this, so treat it as a first indication only.")
        if denied:
            parts.append(f"Reported as absent and not counted: {', '.join(denied)}.")

        parts.append(
            f"Symptom match strength is {STRENGTH_LABELS[confidence].lower()} "
            f"(rule-based score {score:.0f}). This is not a probability."
        )

        if alternatives:
            names = ", ".join(a["name"] for a in alternatives)
            if ambiguous:
                parts.append(
                    f"The same signs also fit {names} closely, so they cannot be told "
                    f"apart from this description. A veterinarian needs to distinguish them."
                )
            else:
                parts.append(f"Other conditions to consider: {names}.")

        parts.append(
            "This is a possible condition based on reported symptoms only. "
            "A confirmed diagnosis requires veterinary examination."
        )

        return " ".join(parts)

    def match(self, query: str) -> TriageResult:
        """
        Run triage on a farmer's free-text query.

        Args:
            query: Raw text from the farmer.

        Returns:
            TriageResult with full explanation and biosecurity guidance.
        """
        if not query or not query.strip():
            return TriageResult(matched=False)

        text   = parse(query, self._vocabulary)
        scored = [(*self._score_disease(text, d), d) for d in self._diseases]
        # Highest score first. Equal scores keep the more severe disease first,
        # because missing it would cost more.
        rank = {"critical": 0, "moderate": 1, "low": 2}
        scored.sort(key=lambda s: (-s[0], rank.get(s[4]["severity"], 3)))

        best_score, best_matched, best_dist, _, best_disease = scored[0]
        named  = [d["name"] for d in self._diseases
                  if any(mentions_alias(a, query) for a in d.get("aliases", []))]
        deaths = reports_many_or_sudden_deaths(text)
        denied = [s for s in dict.fromkeys(s for row in scored for s in row[3]) if s not in best_matched]

        if best_score < CONFIDENCE_THRESHOLD:
            return self._no_match(scored, best_score, named, deaths)

        # Confidence band
        if best_score >= 10:
            confidence = "high"
        elif best_score >= 5:
            confidence = "medium"
        else:
            confidence = "low"

        alternatives = [
            {"name": s[4]["name"], "score": s[0], "severity": s[4]["severity"],
             "signs": [m for m in s[1] if not m.startswith("alias:")]}
            for s in scored[1:] if s[0] >= CONFIDENCE_THRESHOLD
        ][:3]
        ambiguous = bool(alternatives) and alternatives[0]["score"] >= best_score * CLOSE_CALL_RATIO
        signs = [m for m in best_matched if not m.startswith("alias:")]
        if len(signs) < 2:
            confidence = "low"          # One sign is never more than weak evidence
        elif ambiguous and confidence == "high":
            confidence = "medium"

        # Refer when the best match, a close alternative or the deaths call for it
        close = [a for a in alternatives if a["score"] >= best_score * CLOSE_CALL_RATIO]
        vet_referral = (
            best_disease.get("vet_referral", False) or ambiguous or deaths
            or any(a["severity"] == "critical" for a in close)
        )
        when_to_call_vet = best_disease.get("when_to_call_vet", "")
        if deaths and best_disease["severity"] != "critical":
            when_to_call_vet = f"{DEATHS_REFERRAL} {when_to_call_vet}".strip()

        explanation = self._build_explanation(
            best_disease, best_matched, best_dist, best_score,
            confidence, alternatives, ambiguous, denied,
        )
        runner_up_name  = alternatives[0]["name"] if alternatives else None
        runner_up_score = alternatives[0]["score"] if alternatives else 0.0

        result = TriageResult(
            matched               = True,
            disease_name          = best_disease["name"],
            disease_id            = best_disease["id"],
            severity              = best_disease["severity"],
            score                 = best_score,
            matched_symptoms      = [s for s in best_matched if not s.startswith("alias:")],
            distinguishing_matched= best_dist,
            first_aid             = best_disease.get("first_aid", ""),
            treatment             = best_disease.get("treatment", ""),
            prevention            = best_disease.get("prevention", ""),
            biosecurity           = best_disease.get("biosecurity_actions", []),
            when_to_call_vet      = when_to_call_vet,
            vet_referral          = vet_referral,
            sources               = best_disease.get("references", []),
            confidence            = confidence,
            explanation           = explanation,
            runner_up             = runner_up_name,
            runner_up_score       = runner_up_score,
            alternatives          = alternatives,
            ambiguous             = ambiguous,
            denied_symptoms       = denied,
            named_diseases        = named,
        )

        logger.info(
            f"Triage: {result.disease_name} "
            f"(score={best_score:.1f}, conf={confidence})"
        )
        return result

    @staticmethod
    def _no_match(
        scored: list[tuple[Any, ...]],
        best_score: float,
        named: list[str],
        deaths: bool,
    ) -> TriageResult:
        """Explain what was recognised when no disease reaches the threshold."""
        recognised = list(dict.fromkeys(
            s for row in scored for s in row[1] if not s.startswith("alias:")
        ))
        denied = list(dict.fromkeys(s for row in scored for s in row[3]))

        parts = ["The reported signs are not specific enough to suggest one disease."]
        if recognised:
            parts.append(f"Signs recognised: {', '.join(recognised)}.")
        if named:
            parts.append(
                f"You mentioned {', '.join(named)}. A name alone is not evidence, so please "
                f"describe what you see. If you suspect it, contact a veterinarian."
            )
        if deaths:
            parts.append(DEATHS_REFERRAL)
        else:
            parts.append("Give more detail, or consult a veterinarian if birds are unwell.")

        return TriageResult(
            matched          = False,
            score            = best_score,
            matched_symptoms = recognised,
            denied_symptoms  = denied,
            named_diseases   = named,
            vet_referral     = deaths,
            when_to_call_vet = DEATHS_REFERRAL if deaths else "",
            explanation      = " ".join(parts),
        )

    def format_for_prompt(self, result: TriageResult) -> str:
        """
        Format a TriageResult as a structured block for LLM system prompt injection.
        """
        if not result.matched:
            return ""

        vet_note = (
            f"\nVETERINARY REFERRAL: {result.when_to_call_vet}"
            if result.vet_referral or result.when_to_call_vet
            else ""
        )

        biosec = (
            "\nBIOSECURITY ACTIONS REQUIRED:\n" +
            "\n".join(f"- {a}" for a in result.biosecurity)
            if result.biosecurity else ""
        )

        runner_up_note = (
            f"\nALTERNATIVES TO CONSIDER: "
            f"{', '.join(a['name'] for a in result.alternatives)}. Mention these in your response."
            if result.alternatives else ""
        )

        return (
            f"TRIAGE MATCH (symptom match strength: {STRENGTH_LABELS[result.confidence].lower()}):\n"
            f"Possible Disease: {result.disease_name}\n"
            f"Severity: {result.severity.upper()}\n"
            f"Matching symptoms: {', '.join(result.matched_symptoms)}\n"
            f"Distinguishing symptoms reported: {', '.join(result.distinguishing_matched) or 'none'}\n"
            f"Reported as absent: {', '.join(result.denied_symptoms) or 'nothing'}\n"
            f"\nFIRST AID:\n{result.first_aid}\n"
            f"\nTREATMENT:\n{result.treatment}\n"
            f"\nPREVENTION:\n{result.prevention}"
            f"{biosec}"
            f"{vet_note}"
            f"{runner_up_note}\n"
            f"\nSources: {', '.join(result.sources)}"
        )



_engine: TriageEngine | None = None


def get_triage_engine() -> TriageEngine:
    global _engine
    if _engine is None:
        _engine = TriageEngine()
    return _engine


def triage(query: str) -> TriageResult:
    """Convenience function using the singleton engine."""
    return get_triage_engine().match(query)



if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    print("=" * 70)
    print("=" * 70)

    engine = TriageEngine()

    test_cases = [
        ("My chickens have twisted necks, are circling and showing green diarrhoea", "Newcastle Disease"),
        ("Chicks are picking at their own vents and have white watery diarrhoea",     "Gumboro Disease"),
        ("Blood in droppings and pale combs in 3-week-old chicks",                    "Coccidiosis"),
        ("Adult birds dying with sulphur yellow droppings and shrunken pale combs",   "Fowl Typhoid"),
        ("Progressive leg paralysis, one leg forward one leg back, grey eye",         "Marek's Disease"),
        ("Sudden death, blue comb, swollen wattles, mucous from mouth",               "Fowl Cholera"),
        ("Drop in egg production, misshapen eggs and watery egg white with coughing", "Infectious Bronchitis"),
        ("Foul smelling nasal discharge and swollen face sinuses",                    "Infectious Coryza"),
        ("Young chicks gasping with neck extended, brooder pneumonia suspected",      "Aspergillosis"),
        ("Sudden drop in egg production, shell-less eggs, birds appear healthy",      "Egg Drop Syndrome"),
        ("General question about feed formulation",                                   None),
    ]

    passed = 0
    for query, expected in test_cases:
        result = engine.match(query)
        got    = result.disease_name
        ok     = "PASS" if got == expected else "FAIL"
        if ok == "PASS":
            passed += 1
        print(f"\n  [{ok}] Expected: {expected}")
        print(f"        Got     : {got} (score={result.score:.1f}, conf={result.confidence})")
        if result.distinguishing_matched:
            print(f"        Dist.   : {result.distinguishing_matched}")
        if ok == "FAIL":
            print(f"        Query   : {query}")
            print(f"        Explain : {result.explanation[:120]}")

    print(f"\n{'=' * 70}")
    print(f"Results: {passed}/{len(test_cases)} passed")
    print("=" * 70)
    sys.exit(0 if passed == len(test_cases) else 1)