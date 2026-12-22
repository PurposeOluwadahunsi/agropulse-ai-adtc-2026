"""Rule-based triage: regressions for short-alias and spelling bugs."""

import pytest

from core.triage import triage


@pytest.mark.parametrize("query, expected", [
    ("My chickens have twisted necks, are circling and showing green diarrhoea", "Newcastle Disease"),
    ("Chicks are picking at their own vents and have white watery diarrhoea", "Gumboro Disease"),
    ("Blood in droppings and pale combs in 3-week-old chicks", "Coccidiosis"),
    ("Progressive leg paralysis, one leg forward one leg back, grey eye", "Marek's Disease"),
    ("Sudden death, blue comb, swollen wattles, mucous from mouth", "Fowl Cholera"),
    ("Drop in egg production, misshapen eggs and watery egg white with coughing", "Infectious Bronchitis"),
    ("Foul smelling nasal discharge and swollen face sinuses", "Infectious Coryza"),
    ("Young chicks gasping with neck extended, brooder pneumonia suspected", "Aspergillosis"),
    ("Sudden drop in egg production, shell-less eggs, birds appear healthy", "Egg Drop Syndrome"),
])
def test_known_presentations(query, expected):
    assert triage(query).disease_name == expected


@pytest.mark.xfail(reason="Known gap: symptom phrases need an exact match; see README limitations", strict=True)
def test_fowl_typhoid_reworded():
    query = "Adult birds dying with sulphur yellow droppings and shrunken pale combs"
    assert triage(query).disease_name == "Fowl Typhoid"


@pytest.mark.parametrize("query", [
    "What does my flock need, how many feeds per day are needed?",   # "eds"
    "How do I group birds by age?",                                  # "roup"
    "I found and fed the birds around the pond",                     # "nd"
    "How do I store maize for my chickens?",                         # "ai", "ic"
])
def test_short_aliases_do_not_match_inside_words(query):
    result = triage(query)
    assert not result.matched
    assert result.score == 0


def test_short_alias_still_matches_as_a_word():
    with_alias = triage("I think it is ND, there is a twisted neck")
    without    = triage("there is a twisted neck")
    assert with_alias.disease_name == "Newcastle Disease"
    assert with_alias.score > without.score


def test_american_and_british_spelling_agree():
    us = triage("chicks have watery diarrhea and bloody diarrhea")
    uk = triage("chicks have watery diarrhoea and bloody diarrhoea")
    assert us.matched
    assert (us.disease_name, us.score) == (uk.disease_name, uk.score)


def test_empty_query_is_not_matched():
    assert not triage("   ").matched
