"""
Rule-based triage.

These tests check how text is read. No case has been reviewed by a veterinarian,
so passing them is not evidence of clinical accuracy.
"""

import pytest

from core.triage import get_triage_engine, triage
from triage_cases import CASES, GROUPS, demo_and_sample_cases, problems

ALL_CASES = CASES + demo_and_sample_cases()


@pytest.mark.parametrize("case", ALL_CASES, ids=lambda c: f"{c.group}: {c.text[:50]}")
def test_case(case):
    found = problems(case, triage(case.text))
    if case.known_gap:
        if found:
            pytest.xfail(case.known_gap)
        pytest.fail("This known gap now works. Remove known_gap from the case.")
    assert not found, found


def test_every_group_is_described():
    assert {c.group for c in ALL_CASES} == set(GROUPS)


def test_short_alias_adds_to_the_score():
    with_alias = triage("I think it is ND, there is a twisted neck")
    without    = triage("there is a twisted neck")
    assert with_alias.score > without.score


def test_american_and_british_spelling_agree():
    us = triage("chicks have watery diarrhea and bloody diarrhea")
    uk = triage("chicks have watery diarrhoea and bloody diarrhoea")
    assert (us.disease_name, us.score) == (uk.disease_name, uk.score)


@pytest.mark.parametrize("text", ["", "   ", "\n", "!!!", ",,,", "|", "no", "?"])
def test_empty_or_meaningless_text(text):
    result = triage(text)
    assert not result.matched
    assert result.score == 0


@pytest.mark.parametrize("disease", get_triage_engine()._diseases, ids=lambda d: d["id"])
def test_every_vetdb_symptom_is_recognised_as_written(disease):
    """Each phrase in vetdb.json must match itself, whatever the rules do."""
    for symptom in disease["symptoms"]:
        text = f"The birds have {symptom}."
        if symptom in ("no mortality", "no respiratory signs", "flock otherwise appears healthy",
                       "normal bird health otherwise"):
            text += " shell-less eggs."      # These only count beside an abnormal sign
        _, matched, _, _ = get_triage_engine()._score_disease(_parsed(text), disease)
        assert matched, symptom


def _parsed(text):
    from core.symptom_matching import parse
    return parse(text, get_triage_engine()._vocabulary)


def test_a_full_symptom_list_identifies_its_own_disease():
    for disease in get_triage_engine()._diseases:
        assert triage(". ".join(disease["symptoms"])).disease_name == disease["name"]


def test_denied_signs_are_reported_back():
    result = triage("twisted neck and circling, no coughing")
    assert result.denied_symptoms == ["coughing"]
    assert "Reported as absent" in result.explanation


def test_close_scores_are_uncertain_and_referred():
    result = triage("wattles are swollen and the comb is pale")
    assert result.ambiguous and result.vet_referral
    assert result.confidence != "high"
    assert "cannot be told apart" in result.explanation


def test_score_is_never_called_a_probability():
    text = triage("twisted neck and circling").explanation
    assert "not a probability" in text
    assert "%" not in text


def test_naming_a_disease_is_not_evidence():
    result = triage("Could this be bird flu?")
    assert not result.matched
    assert result.named_diseases == ["Avian Influenza"]
    assert "contact a veterinarian" in result.explanation


def test_long_text_is_handled_quickly():
    import time
    start = time.perf_counter()
    triage("the birds are coughing and gasping with blood in the droppings, " * 300)
    assert time.perf_counter() - start < 5
