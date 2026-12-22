"""
Cases for the triage evaluation. Used by tests/test_triage.py and by
scripts/evaluate_triage.py, which writes docs/TRIAGE_EVALUATION.md.

Every expected result follows from the symptom lists in knowledge/vetdb.json.
All texts were written by developers. None has been reviewed by a veterinarian,
so these cases test how text is read. They say nothing about clinical accuracy.
"""

from __future__ import annotations

from dataclasses import dataclass, field

GROUPS = {
    "regression":   "Presentations from the project's original self-check",
    "demo":         "The six Demo Mode scenarios",
    "sample":       "The five samples on the consultation page",
    "abbreviation": "Short disease codes and names",
    "substring":    "Codes hidden inside ordinary words",
    "spelling":     "British and American spelling, singular and plural",
    "variation":    "The same signs in other words",
    "negation":     "Signs the farmer says are absent",
    "not_a_denial": "A negative word that does not deny the sign",
    "attribution":  "Which part of the bird is described",
    "competing":    "Signs shared by several diseases",
    "unrelated":    "Farming questions with no illness",
    "deaths":       "Deaths without a recognisable disease",
    "unseen":       "Written last and never used to adjust the rules",
}


@dataclass(frozen=True)
class Case:
    group:     str
    text:      str
    disease:   str | None                 # None: no disease should be suggested
    present:   list[str] = field(default_factory=list)
    absent:    list[str] = field(default_factory=list)
    vet:       bool | None = None
    ambiguous: bool | None = None
    known_gap: str = ""                   # Why this case is expected to fail


def problems(case: Case, result) -> list[str]:
    """Differences between a triage result and what the case expects."""
    found = []
    if result.disease_name != case.disease:
        found.append(f"suggested {result.disease_name or 'no disease'}, expected {case.disease or 'no disease'}")
    found += [f"missed '{s}'" for s in case.present if s not in result.matched_symptoms]
    found += [f"wrongly counted '{s}'" for s in case.absent if s in result.matched_symptoms]
    if case.vet is not None and result.vet_referral != case.vet:
        found.append(f"vet referral is {result.vet_referral}")
    if case.ambiguous is not None and result.ambiguous != case.ambiguous:
        found.append(f"ambiguous is {result.ambiguous}")
    return found


CASES: list[Case] = [
    # regression
    Case("regression", "My chickens have twisted necks, are circling and showing green diarrhoea", "Newcastle Disease", vet=True),
    Case("regression", "Chicks are picking at their own vents and have white watery diarrhoea", "Gumboro Disease", vet=True),
    Case("regression", "Blood in droppings and pale combs in 3-week-old chicks", "Coccidiosis"),
    Case("regression", "Adult birds dying with sulphur yellow droppings and shrunken pale combs", "Fowl Typhoid", vet=True),
    Case("regression", "Progressive leg paralysis, one leg forward one leg back, grey eye", "Marek's Disease", vet=True),
    Case("regression", "Sudden death, blue comb, swollen wattles, mucous from mouth", "Fowl Cholera", vet=True),
    Case("regression", "Drop in egg production, misshapen eggs and watery egg white with coughing", "Infectious Bronchitis"),
    Case("regression", "Foul smelling nasal discharge and swollen face sinuses", "Infectious Coryza"),
    Case("regression", "Young chicks gasping with neck extended, brooder pneumonia suspected", "Aspergillosis"),
    Case("regression", "Sudden drop in egg production, shell-less eggs, birds appear healthy", "Egg Drop Syndrome"),
    Case("regression", "General question about feed formulation", None),
    Case("regression", "several chickens have sudden deaths, greenish diarrhea, coughing, and a sharp drop in feed intake", "Newcastle Disease", vet=True),
    # abbreviation
    Case("abbreviation", "I think it is ND, there is a twisted neck", "Newcastle Disease"),
    Case("abbreviation", "Suspected CRD, foamy eye discharge", "Chronic Respiratory Disease"),
    Case("abbreviation", "How do I vaccinate against bird flu?", None),
    Case("abbreviation", "What is the infectious bronchitis vaccine schedule?", None),
    Case("abbreviation", "Is Newcastle common in the dry season?", None),
    Case("abbreviation", "I gave 50 mg of medicine and the birds are coughing", None, present=["coughing"]),
    # substring
    Case("substring", "What does my flock need, how many feeds per day are needed?", None),
    Case("substring", "How do I group birds by age?", None),
    Case("substring", "I found and fed the birds around the pond", None),
    Case("substring", "How do I store maize for my chickens?", None),
    Case("substring", "My birds are coughing and I found it yesterday", None, present=["coughing"]),
    # spelling
    Case("spelling", "chicks have watery diarrhea and bloody diarrhea", "Coccidiosis", present=["bloody diarrhoea"]),
    Case("spelling", "chicks have watery diarrhoea and bloody diarrhoea", "Coccidiosis", present=["bloody diarrhoea"]),
    Case("spelling", "The bird has a TWISTED NECK!!  It is   circling", "Newcastle Disease"),
    Case("spelling", "a pale comb and blood in the dropping", "Coccidiosis", present=["pale comb", "blood in droppings"]),
    Case("spelling", "pale combs and blood in the droppings", "Coccidiosis", present=["pale comb", "blood in droppings"]),
    Case("spelling", "gray iris and skin tumors", "Marek's Disease", present=["grey iris", "skin tumours"]),
    Case("spelling", "hemorrhage on the legs", "Avian Influenza", present=["haemorrhage on legs"], vet=True),
    # variation
    Case("variation", "Blood in the droppings", "Coccidiosis", present=["blood in droppings"]),
    Case("variation", "Bloody droppings", "Coccidiosis", present=["blood in droppings"]),
    Case("variation", "Droppings containing blood", "Coccidiosis", present=["blood in droppings"]),
    # negation
    Case("negation", "The birds are not coughing.", None, absent=["coughing"]),
    Case("negation", "There is no coughing.", None, absent=["coughing"]),
    Case("negation", "The birds stopped coughing.", None, absent=["coughing"]),
    Case("negation", "I have not observed coughing.", None, absent=["coughing"]),
    Case("negation", "The birds are not coughing, but they are gasping.", None, present=["gasping"], absent=["coughing"]),
    Case("negation", "No blood in the droppings", None, absent=["blood in droppings"]),
    Case("negation", "no coughing, sneezing or gasping", None, absent=["coughing", "sneezing", "gasping"]),
    Case("negation", "The birds are not coughing and not gasping, no twisted neck, no circling", None,
         absent=["coughing", "gasping", "twisted neck", "circling"], vet=False),
    Case("negation", "The coughing has stopped but there are green droppings and circling", "Newcastle Disease",
         present=["greenish droppings", "circling"], absent=["coughing"]),
    Case("negation", "the swelling on the wattles is gone", None, absent=["swollen wattles"]),
    # not_a_denial
    Case("not_a_denial", "The birds are coughing.", None, present=["coughing"]),
    Case("not_a_denial", "They have not stopped coughing and some are gasping", "Infectious Bronchitis", present=["coughing", "gasping"]),
    Case("not_a_denial", "They won't stop coughing, twisted neck", "Newcastle Disease", present=["coughing", "twisted neck"]),
    Case("not_a_denial", "Birds are not only coughing but also gasping with twisted necks", "Newcastle Disease", present=["coughing", "gasping", "twisted neck"]),
    Case("not_a_denial", "The medicine did not help the coughing", None, present=["coughing"]),
    # attribution
    Case("attribution", "combs are fine and wattles blue", None, absent=["blue discoloration of comb"]),
    Case("attribution", "swollen wattles, blue comb", "Fowl Cholera", present=["swollen wattles", "blue discoloration of comb"], absent=["cyanosis of comb and wattles"]),
    # competing
    Case("competing", "wattles are swollen and the comb is pale", "Fowl Cholera", ambiguous=True, vet=True),
    Case("competing", "coughing, sneezing and gasping", "Infectious Bronchitis"),
    Case("competing", "nervous signs, nasal discharge and swollen head", "Avian Influenza", ambiguous=True, vet=True),
    Case("competing", "yellowish diarrhoea and bloody diarrhoea", "Coccidiosis"),
    # unrelated
    Case("unrelated", "My birds are healthy, how much feed do they need?", None, vet=False),
    # deaths
    Case("deaths", "40 of my birds died suddenly today", None, vet=True),
    Case("deaths", "No birds died this week", None, vet=False),
    # Written after the first version of the rules, then used to correct them
    # variation
    Case('variation', 'Some of my layers have a bent, twisted neck and keep circling around', 'Newcastle Disease', present=['twisted neck', 'circling']),
    Case('variation', 'Greenish stool, sneezing, and a few have paralysed legs', 'Newcastle Disease', present=['sneezing']),
    Case('variation', "There's blood mixed in with the chicks' poop and they look pale at the comb", 'Coccidiosis', present=['blood in droppings', 'pale comb']),
    Case('variation', 'Droppings are red and the chicks are losing weight', 'Coccidiosis', present=['reddish droppings', 'weight loss']),
    Case('variation', 'Eggs are coming out misshapen with watery white, and the hens are coughing', 'Infectious Bronchitis', present=['misshapen eggs', 'watery egg white', 'coughing']),
    Case('variation', 'Face is swollen, smelly discharge from the nose', 'Infectious Coryza', present=['swollen face']),
    Case('variation', 'Bubbles... foamy eyes with discharge, cough has been spreading slowly in the flock', 'Chronic Respiratory Disease', present=['foamy eye discharge', 'slow spread through flock']),
    Case('variation', 'One leg stretched forward and one leg back, the eye has a grey iris', "Marek's Disease", present=['one leg forward one leg back', 'grey iris']),
    Case('variation', 'Sulfur-yellow diarrhea and the comb is pale and shrunken', 'Fowl Typhoid', present=['sulphur yellow diarrhoea', 'pale shrunken comb']),
    Case('variation', 'Bleeding under the skin of the legs, face and head swollen, comb and wattles are blue', 'Avian Influenza', present=['swollen face', 'swollen head', 'cyanosis of comb and wattles']),
    Case('variation', 'Chicks sit huddled, white watery diarrhoea, vent feathers soiled', 'Gumboro Disease', present=['soiled vent feathers', 'whitish diarrhoea', 'huddling']),
    Case('variation', 'wattles swelled up, mucus coming from the mouth, three found dead suddenly', 'Fowl Cholera', present=['swollen wattles', 'mucous discharge from mouth', 'sudden death']),
    Case('variation', 'Brooder chicks are breathing fast and gasping, very sleepy', None, present=['gasping']),
    Case('variation', 'Necks are twisting and the droppings have turned green', 'Newcastle Disease', present=['twisted neck', 'greenish droppings']),
    Case('variation', 'Chick dey sneeze and cough, nose dey run', 'Infectious Bronchitis', present=['sneezing', 'coughing']),
    Case('variation', 'My chicks have been pecking and picking their vents, droppings are watery and white', 'Gumboro Disease', present=['picking at their own vent']),
    Case('variation', 'Egg production fell sharply and eggs are soft shelled', 'Egg Drop Syndrome', present=['soft-shelled eggs']),
    Case('variation', 'the birds have stopped laying and have swollen heads and are bleeding at the legs', 'Avian Influenza', present=['swollen head']),
    Case('variation', '50 birds dead since yesterday with haemorrhage on the feet and swollen face', 'Avian Influenza', present=['haemorrhage on feet', 'swollen face']),
    Case('variation', 'wattles swollen, head shaking', 'Fowl Cholera', present=['swollen wattles']),
    Case('variation', 'Healthy flock but shells are pale and thin, production dropped', 'Egg Drop Syndrome', present=['thin-shelled eggs']),
    Case('variation', 'Grey eyes and split legs in 14 week pullets', "Marek's Disease"),
    # negation
    Case('negation', 'My flock does not have twisted necks or paralysis', None, absent=['twisted neck', 'paralysis']),
    Case('negation', 'No sign of blood in their stool', None, absent=['blood in droppings']),
    Case('negation', "They aren't sneezing. They're gasping", None, present=['gasping'], absent=['sneezing']),
    Case('negation', 'We have never seen circling in this flock', None, absent=['circling']),
    Case('negation', 'The hens have no swollen wattles and no blue comb', None, absent=['swollen wattles', 'blue discoloration of comb']),
    Case('negation', 'Birds were gasping last week but have now recovered', None, absent=['gasping']),
    Case('negation', 'None of the chicks is trembling', None, absent=['trembling']),
    Case('negation', 'neither coughing nor sneezing but the neck is twisted', 'Newcastle Disease', present=['twisted neck'], absent=['coughing', 'sneezing']),
    Case('negation', "The birds don't cough but they sneeze", None, present=['sneezing'], absent=['coughing']),
    Case('negation', 'no mortality, no coughing, eggs have pale shells and some have no shells', 'Egg Drop Syndrome', present=['pale-shelled eggs', 'shell-less eggs', 'no mortality'], absent=['coughing']),
    Case('negation', 'Coughing? No. Sneezing? No. Just green diarrhoea and wing drooping', 'Newcastle Disease', present=['green diarrhoea', 'wing drooping'], absent=['coughing', 'sneezing']),
    Case('negation', "The coughing hasn't been observed since Monday", None, absent=['coughing']),
    Case('negation', "I haven't seen any deaths or swelling of the face", None, absent=['swollen face']),
    Case('negation', 'No longer gasping', None, absent=['gasping']),
    Case('negation', 'No green or bloody droppings', None, absent=['greenish droppings', 'blood in droppings']),
    Case('negation', 'the neck is not twisted', None, absent=['twisted neck']),
    Case('negation', "The combs are not pale and there isn't blood in droppings", None, absent=['pale comb', 'blood in droppings']),
    Case('negation', 'The birds are free of nasal discharge but have foamy discharge in the eyes and air sacculitis', 'Chronic Respiratory Disease', present=['foamy eye discharge'], absent=['nasal discharge']),
    # not_a_denial
    Case('not_a_denial', "My hens' eggs have no shell and the shells of others are pale", 'Egg Drop Syndrome', present=['shell-less eggs']),
    Case('not_a_denial', 'The vet said it is not Newcastle, but the birds have twisted necks and are circling', 'Newcastle Disease', present=['twisted neck', 'circling']),
    Case('not_a_denial', 'not eating, twisted neck, green diarrhoea', 'Newcastle Disease', present=['loss of appetite', 'twisted neck', 'green diarrhoea']),
    Case('not_a_denial', 'I do not know why my chicks have bloody diarrhoea', 'Coccidiosis', present=['bloody diarrhoea']),
    Case('not_a_denial', 'Without treatment the birds with swollen faces and foul smelling discharge from the nose get worse', 'Infectious Coryza', present=['swollen face']),
    Case('not_a_denial', 'The antibiotics did not stop the coughing', None, present=['coughing']),
    Case('not_a_denial', 'No improvement, still coughing and gasping', 'Infectious Bronchitis', present=['coughing', 'gasping']),
    Case('not_a_denial', "no deaths yet but there's blood in the droppings and combs are pale", 'Coccidiosis', present=['blood in droppings', 'pale comb']),
    Case('not_a_denial', 'There is no blood, but the droppings are reddish and the birds are losing weight', 'Coccidiosis', present=['reddish droppings', 'weight loss']),
    Case('not_a_denial', 'Birds not vaccinated, now have twisted neck and paralysis', 'Newcastle Disease', present=['twisted neck', 'paralysis']),
    Case('not_a_denial', 'we did not isolate the coughing birds', None, present=['coughing']),
    Case('not_a_denial', 'not drinking and blood in stool', 'Coccidiosis', present=['blood in droppings']),
    Case('not_a_denial', 'No medicine given. Blood in faeces, pale combs', 'Coccidiosis', present=['blood in droppings', 'pale comb']),
    # attribution
    Case('attribution', 'Droppings are normal, not bloody and not green', None, absent=['blood in droppings', 'greenish droppings']),
    Case('attribution', 'The comb is red and droppings are white', None, absent=['reddish droppings']),
    Case('attribution', 'Pale feed was given and the comb is bright red', None, absent=['pale comb']),
    Case('attribution', 'blood on the wing, droppings are normal', None, absent=['blood in droppings']),
    Case('attribution', 'Their eyes are clear and noses are clean', None, absent=['watery eyes', 'nasal discharge']),
    Case('attribution', 'Litter is wet and smells', None, absent=['foul-smelling nasal discharge']),
    Case('attribution', 'How much blood meal should I add to feed? droppings are fine', None, absent=['blood in droppings']),
    # unrelated
    Case('unrelated', 'What is the best feed for 3 week old broilers?', None),
    Case('unrelated', 'How many eggs should 200 layers produce per day?', None),
    Case('unrelated', 'When should I give the Lasota vaccine?', None),
    Case('unrelated', 'How do I control rats in the poultry house?', None),
    Case('unrelated', 'Can the AI tell me the price of maize?', None),
    Case('unrelated', 'I need a loan to expand my farm to 500 birds', None),
    Case('unrelated', 'What litter is best, wood shavings or rice husk?', None),
    Case('unrelated', 'How do I prevent coccidiosis in broilers?', None),
    Case('unrelated', 'Egg production is good and birds are healthy', None),
    Case('unrelated', 'Combs look purple and the wattles are puffy', None),
    # deaths
    Case('deaths', 'Twelve birds died overnight', None, vet=True),
    Case('deaths', 'I lost 30 chicks today', None, vet=True),
    # unseen
    Case("unseen", "Two of the pullets drag one leg behind and the other goes in front", None),
    Case("unseen", "The chickens cough all night and there is a rattling sound when they breathe", None, present=["coughing"]),
    Case("unseen", "Yellow diarrhoea in the adult hens, many died suddenly", "Fowl Typhoid", vet=True,
         known_gap="'many' refers back to the adult hens; references between clauses are not followed. The vet referral is still given."),
    Case("unseen", "I noticed the birds shaking their heads, swollen faces and watery eyes", "Infectious Coryza"),
    Case("unseen", "There were no twisted necks yesterday but today two birds have twisted necks", "Newcastle Disease", present=["twisted neck"]),
    Case("unseen", "Not one of them is sneezing", None, absent=["sneezing"]),
    Case("unseen", "Apart from a pale comb they seem fine, no diarrhoea", None,
         known_gap="The weights in vetdb.json let one distinguishing sign reach the threshold. The match is shown as weak."),
    Case("unseen", "Comb and wattles pale, birds thin and droppings bloody", "Coccidiosis", present=["pale comb", "pale wattles", "blood in droppings"]),
    Case("unseen", "They have loss of appetite and depression but without nasal discharge", None, absent=["nasal discharge"]),
    Case("unseen", "Does twisted neck always mean Newcastle?", None,
         known_gap="A general question that names a sign is read as an observation."),
    Case("unseen", "Eggs with thin shells, but no coughing or sneezing", "Egg Drop Syndrome", absent=["coughing", "sneezing"]),
    Case("unseen", "chicks with yolk sac infection and swollen navel", None),
    Case("unseen", "the young ones are huddling by the lamp, ruffled feathers, watery droppings", None),
    Case("unseen", "Wing and leg paralysis in one bird, others are okay", "Marek's Disease", vet=True),
]


def demo_and_sample_cases() -> list[Case]:
    """The texts shipped in the application, read from the application itself."""
    import ast
    import re
    from pathlib import Path

    from ui.demo import DEMO_CASES

    source  = (Path(__file__).resolve().parent.parent / "app.py").read_text(encoding="utf-8")
    samples = ast.literal_eval(re.search(r"SAMPLE_QUERIES = (\{.*?\n\})", source, re.S).group(1))
    expected = {
        "Respiratory": "Newcastle Disease", "Digestive": "Gumboro Disease", "Bloody stool": "Coccidiosis",
        "Sudden death": "Fowl Cholera", "Egg quality": "Egg Drop Syndrome",
    }
    return (
        [Case("demo", c["query"], c["title"]) for c in DEMO_CASES]
        + [Case("sample", text, expected[name]) for name, text in samples.items()]
    )
