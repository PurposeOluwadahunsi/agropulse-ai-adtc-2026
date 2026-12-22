"""
Matching of farmers' free text against the symptom phrases in vetdb.json.

This module only decides whether a phrase that already exists in vetdb.json is
reported, denied or absent. It holds no disease knowledge: diseases, symptoms
and weights all come from vetdb.json.

How a text is read:

    1. Rewrite    fixed expressions ("not eating") to the wording vetdb.json uses.
    2. Tokenise   into words, commas and sentence breaks.
    3. Normalise  spelling, plurals and word forms ("coughed" -> "cough").
    4. Negate     mark the words covered by "no", "not", "stopped" and so on.
    5. Match      a phrase when all its words appear close together in one
                  sentence and describe the same thing.

Everything is a small table or a short rule, so a wrong result can be traced.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import product

BREAK = "|"   # End of a sentence or of a contrasting clause
COMMA = ","

# ── 1. Fixed expressions ──────────────────────────────────────────
# Each right-hand side is wording used in vetdb.json. Only expressions with the
# same plain meaning belong here. Do not add clinical judgement.

# Wording that means the same as a vetdb.json phrase but shares too few words
# with it. "Cyanosis" is the clinical word for blue discolouration.
EQUIVALENTS: dict[str, tuple[str, ...]] = {
    "cyanosis of comb and wattles": ("blue comb and wattles",),
    "mucous discharge from mouth": ("mucus from mouth",),
    "flock otherwise appears healthy": ("birds appear healthy",),
}

_NUMBER = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty)"
_NUMBER_WORDS = frozenset(_NUMBER[3:-1].split("|")[1:]) - {"one"}

_REWRITES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(pattern), replacement)
    for pattern, replacement in [
        # "Coughing? No." is a denial
        (r"([^.;!?\n]{1,60})\?\s*no\b(?=\s*(?:[.,;!\n]|$))", r"no \1"),
        # "wont", "havent": typed without the apostrophe
        (r"\b(do|does|did|is|are|was|were|has|have|had|wo|ca|could|would|should)nt\b", r"\1 not"),
        (r"\b(?:can ?not|cant|ca not)\b", "can not"),
        (r"\bwo not\b", "will not"),
        # Loss of appetite. Handled before negation because "not" is part of the sign.
        (r"\b(?:(?:do|does|did|are|is|will|have|has|can)\s+)?not\s+(?:been\s+)?(?:eat|eats|eaten|eating|feeding)\b(?!\s+(?:less|poorly))",
         "loss of appetite"),
        (r"\b(?:stopped|stop|refuse|refuses|refused|refusing)(?:\s+to)?\s+(?:eat|eating|feed|feeding)\b", "loss of appetite"),
        (r"\b(?:no|poor|lost(?: their)?|without)\s+appetite\b", "loss of appetite"),
        (r"\boff\s+(?:their\s+)?feed\b", "loss of appetite"),
        # Laboured breathing
        (r"\b(?:breath(?:e|es|ing)?)\s+(?:with|has)\s+(?:difficulty|trouble)\b", "laboured breathing"),
        (r"\b(?:difficulty|trouble|difficult|struggling|struggle)\s+(?:in\s+|to\s+|with\s+)?breath(?:e|ing)?\b", "laboured breathing"),
        # Nasal discharge
        (r"\b(?:runny|running)\s+nos(?:e|es|trils)\b", "nasal discharge"),
        # Shell-less eggs
        (r"\bshell\s*-?\s*less\b", "shellless"),
        (r"\b(?:no|without|without any|lack|lacking)\s+shells?\b", "shellless"),
        (r"\bgasping\s+with\s+(?:their\s+|the\s+)?necks?\s+(?:extended|stretched|outstretched)\b", "gasping extended neck to breathe"),
        # Poor growth
        (r"\b(?:(?:do|does|are|is)\s+)?not\s+growing(?:\s+(?:well|properly))?\b|\bstunted(?:\s+growth)?\b", "reduced growth rate and poor growth"),
        # Birds lost are birds that died
        (rf"\blost\s+(?:about\s+|over\s+|more\s+than\s+)*({_NUMBER}|many|several|some)\s+(?:of\s+(?:my|our|the)\s+)?(birds|chicks|chickens|hens|broilers|layers)\b", r"\1 \2 died"),
        # Lower egg production
        (r"\b(?:fewer|less)\s+eggs\b", "reduced egg production"),
        # Ages are not durations: "3-week-old" must not match "weeks of coughing"
        (rf"\b({_NUMBER})\s*-?\s*weeks?\s*-?\s*old\b", r"age\1week"),
        (rf"\b({_NUMBER})\s*-?\s*weeks?\s+of\s+age\b", r"age\1week"),
        # Cough lasting weeks is what vetdb.json calls chronic
        (rf"\b(cough\w*)((?:\s+and\s+\w+)?\s+(?:for|over|since)\s+(?:the\s+)?(?:past\s+|last\s+|about\s+|more\s+than\s+)*(?:{_NUMBER}\s+|several\s+|many\s+)?(?:weeks|months))\b",
         r"chronic \1\2"),
        # Phrases that look like negation but are not
        (r"\bnot\s+(?:only|just)\b", "also"),
        (r"\b(?:not\s+sure|no\s+idea|do\s+not\s+know|does\s+not\s+know|not\s+certain)\b", "unsure"),
        (r"\bno\s+doubt\b", "certainly"),
        # Double negatives keep the sign: "have not stopped coughing"
        (r"\b(?:not|never|will not|can not|without)\s+(?:yet\s+)?(?:stop|stops|stopped|stopping|ceased|cease)\b", "still"),
    ]
]

# ── 3. Word forms ─────────────────────────────────────────────────

_WORD_FORMS: dict[str, str] = {}


def _forms(base: str, *variants: str) -> None:
    for word in (base, *variants):
        _WORD_FORMS[word] = base


_forms("cough", "coughs", "coughed", "coughing")
_forms("sneeze", "sneezes", "sneezed", "sneezing")
_forms("gasp", "gasps", "gasped", "gasping")
_forms("circle", "circles", "circled", "circling")
_forms("tremble", "trembles", "trembled", "trembling")
_forms("huddle", "huddles", "huddled", "huddling")
_forms("twist", "twisted", "twists", "twisting")
_forms("droop", "droops", "drooped", "drooping", "droopy")
_forms("swollen", "swell", "swells", "swelled", "swelling", "swellings")
_forms("shrunken", "shrunk", "shrinking", "shriveled", "shrivelled")
_forms("pick", "picks", "picked", "picking")
_forms("extended", "extend", "extending", "extends", "stretched", "stretching", "outstretched")
_forms("breath", "breathe", "breathes", "breathing")
_forms("spread", "spreads", "spreading")
_forms("shake", "shakes", "shaking")
_forms("grow", "grows", "growing", "growth")
_forms("lose", "loss", "lost", "losing", "loses")
_forms("reluctant", "reluctance")
_forms("move", "moves", "moving", "movement")
_forms("paralysis", "paralysed", "paralyzed", "paralysing", "paralyzing")
_forms("death", "deaths", "die", "dies", "died", "dead", "dying", "mortality", "mortalities")
_forms("sudden", "suddenly")
_forms("slow", "slowly")
_forms("severe", "severely")
_forms("blood", "bloody")
_forms("red", "reddish")
_forms("green", "greenish")
_forms("white", "whitish", "whites")
_forms("yellow", "yellowish")
_forms("brown", "brownish")
_forms("blue", "bluish", "blueish")
_forms("laboured", "labored", "difficulty")
_forms("foamy", "foaming", "frothy")
_forms("smell", "smelly", "smelling", "smells")
_forms("nasal", "nose", "noses", "nostril", "nostrils")
_forms("mucous", "mucus")
_forms("healthy", "health")
_forms("soiled", "soil")
_forms("reduce", "reduced", "reduces", "reduction", "drop", "drops", "dropped",
       "decline", "declined", "declining", "decrease", "decreased", "decreasing",
       "fell", "fallen", "falling")
_forms("feed", "feeds")
_forms("intake", "consumption")
_forms("dropping", "droppings", "stool", "stools", "faeces", "feces", "poop", "poops", "dung", "excreta")
_forms("diarrhoea", "diarrhea", "diarrhoeas", "diarrheas")
_forms("anaemia", "anemia")
_forms("anaemic", "anemic")
_forms("haemorrhage", "hemorrhage", "haemorrhages", "hemorrhages")
_forms("oedema", "edema")
_forms("sulphur", "sulfur")
_forms("grey", "gray")
_forms("tumour", "tumor", "tumours", "tumors")
_forms("mouldy", "moldy")
_forms("discolour", "discoloration", "discolouration", "discoloured", "discolored")
_forms("shell", "shells", "shelled")
_forms("foot", "feet")
_forms("bird", "birds", "chicken", "chickens", "hen", "hens", "fowl", "fowls",
       "layer", "layers", "broiler", "broilers")
_forms("flock", "flocks")
_forms("appear", "appears", "look", "looks", "seem", "seems")

# Words that carry no evidence. They may sit inside a phrase without breaking it
# and are left out of the phrases themselves.
_FILLER = frozenset("""
    a an the of in on at to from their its his her my our your this that these those own
    is are was were be been being has have had do does did will it they them he she we i
    very quite so too really extremely slightly somewhat rather all some many several most
    few any other others also still again now today yesterday appear become became turn
    turned turning get got getting gets show shows showing shown have having with about
    near inside around over through throughout across more discolour tinge form case normal otherwise persisting off out up
""".split())

_CONJUNCTIONS = frozenset({"and", "or", "nor", COMMA})
_AUXILIARIES = frozenset("is are was were have has had been look appear turn turned became become".split())
_DETERMINERS = frozenset("the their a an some many several they it he she we i my our there this these those".split())

# What is described, and how. Used so "swollen wattles and pale comb" is not read
# as "swollen comb".
_NOUNS = frozenset("""
    comb wattle eye face neck head wing leg foot vent feather sinus joint nasal mouth skin shell
    egg dropping diarrhoea iris pupil production feed intake appetite weight conversion throat
    beak body crop litter water lung
""".split())
_DESCRIPTORS = frozenset("""
    twist swollen blue pale red green white yellow brown grey watery blood foamy foul smell
    shrunken soiled droop ruffled rough dull soft thin misshapen deformed reduce lose shellless
    mucous wet sudden healthy fine ok okay good enlarged irregular paralysis extended
""".split())

# ── 4. Negation ───────────────────────────────────────────────────

_NEGATORS = frozenset("no not never without neither nor none zero absent absence deny denies denied free".split())
_STOPPERS = frozenset("stopped stop stops ceased cease recovered resolved cleared disappeared subsided".split())
_ENDED = _STOPPERS | {"absent", "gone"}
_SEEN = frozenset("seen observed noticed present detected found visible there happening".split())
# Words allowed between "no" and the sign it denies ("not observed any coughing").
_NEGATION_BRIDGE = _FILLER | _SEEN | frozenset("""
    sign signs symptom symptoms evidence see notice observe hear heard yet single unusual serious
    severe bad heavy longer bird chick none i one case ever from abnormal new further
""".split())
_CONTRASTS = frozenset("but however although though yet except while whereas instead then".split())
_TIME_WORDS = frozenset("now today yesterday already completely since last week weeks ago recently this morning".split())


@dataclass(frozen=True)
class Phrase:
    """A vetdb.json phrase reduced to the words that must be present."""
    text:     str
    words:    tuple[str, ...]
    negative: bool = False   # "no mortality": the sign is the absence of something


@dataclass
class ParsedText:
    """A farmer's text, ready to be matched."""
    raw:      str
    segments: list[list[str]] = field(default_factory=list)
    negated:  list[list[bool]] = field(default_factory=list)


def _normalise_word(word: str) -> str:
    if word in _WORD_FORMS:
        return _WORD_FORMS[word]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        if word.endswith("ies"):
            singular = word[:-3] + "y"
        elif word.endswith(("sses", "uses", "xes", "ches", "shes")):
            singular = word[:-2]
        else:
            singular = word[:-1]
        return _WORD_FORMS.get(singular, singular)
    return word


def _tokenise(text: str) -> list[str]:
    text = text.lower().replace("’", "'").replace("‘", "'")
    text = re.sub(r"\bcan't\b", "cannot", text)
    text = re.sub(r"\bwon't\b", "will not", text)
    text = re.sub(r"n't\b", " not", text)
    text = re.sub(r"'s\b", "", text).replace("'", "")
    text = re.sub(r"(?<=\d)[.,](?=\d)", "", text)          # 1,200 is one number
    text = re.sub(r"[ \t]+", " ", text)
    for pattern, replacement in _REWRITES:
        text = pattern.sub(replacement, text)
    text = re.sub(r"[.;:!?\n()]+", f" {BREAK} ", text)
    text = re.sub(r"[^\w\s,|]", " ", text)
    text = text.replace(",", f" {COMMA} ")

    words = text.split()
    tokens = []
    for i, word in enumerate(words):
        # "production is dropping" is a fall, not faeces
        if word == "dropping" and any(w.startswith("production") for w in words[max(0, i - 4):i]):
            word = "reduced"
        tokens.append(BREAK if word in _CONTRASTS else _normalise_word(word))
    return tokens


def _is_ing_pair(raw: list[str], left: int, right: int) -> bool:
    return raw[left] in _ING_SIGNS and raw[right] in _ING_SIGNS


_ING_SIGNS = frozenset({"cough", "sneeze", "gasp", "circle", "tremble", "huddle"})


def _mark_negation(tokens: list[str], vocabulary: frozenset[str]) -> list[bool]:
    """
    Mark the words denied by a negation.

    The scope is short on purpose. It ends at a contrast, at a comma or "and"
    (unless the list is joined by "or"), and at any word that is neither a sign
    nor a small linking word. Missing a denial only costs precision; hiding a
    real sign could cost a flock.
    """
    negated = [False] * len(tokens)

    for i, token in enumerate(tokens):
        if token in _NEGATORS or token in _ENDED:
            # Forward: "no coughing", "stopped coughing"
            last_sign = None
            j = i + 1 if token != "gone" else len(tokens)      # "gone off feed" denies nothing
            while j < len(tokens):
                word = tokens[j]
                if word in _NEGATORS and last_sign is not None:
                    break
                if word in ("or", "nor"):
                    pass
                elif word == COMMA:
                    # "no coughing, sneezing or gasping" is one list
                    rest = tokens[j + 1:]
                    joiner = next((w for w in rest if w in _CONJUNCTIONS - {COMMA} or w in _DETERMINERS
                                   or w in _AUXILIARIES or w in _NEGATORS), None)
                    if joiner not in ("or", "nor"):
                        break
                elif word == "and":
                    if last_sign is None or j + 1 >= len(tokens) or not _is_ing_pair(tokens, last_sign, j + 1):
                        break
                elif word == "with" and last_sign is not None:
                    break
                elif word in vocabulary and word not in _NEGATION_BRIDGE:
                    negated[j] = True
                    last_sign = j
                elif word in _NEGATION_BRIDGE:
                    if last_sign is not None and word in _AUXILIARIES:
                        break
                else:
                    break
                j += 1

            # Backward: "coughing has stopped", "gasping was not seen"
            follow = [w for w in tokens[i + 1:] if w not in _TIME_WORDS]
            if token in _ENDED:
                ends_clause = not follow or follow[0] in (COMMA, "and")
            else:
                seen = [w for w in follow if w not in _FILLER]
                dated = any(w in ("since", "for", "yet") for w in tokens[i + 1:i + 5])
                ends_clause = token in ("not", "never") and bool(seen) and seen[0] in _SEEN and (
                    len(seen) == 1 or seen[1] in _CONJUNCTIONS or dated)
            if ends_clause:
                k = i - 1
                found = False
                while k >= 0:
                    word = tokens[k]
                    if word in vocabulary and word not in _NEGATION_BRIDGE:
                        negated[k] = True
                        found = True
                    elif word == "and" and found and k > 0 and _is_ing_pair(tokens, k + 1, k - 1):
                        pass
                    elif word in _NEGATION_BRIDGE and word not in _NEGATORS:
                        pass
                    else:
                        break
                    k -= 1
    return negated


@lru_cache(maxsize=None)
def compile_phrase(text: str) -> Phrase:
    """Reduce a vetdb.json phrase to its required words."""
    tokens = [t for t in _tokenise(text) if t not in (BREAK, COMMA, "and", "or")]
    negative = bool(tokens) and tokens[0] == "no"
    words = [t for t in tokens if t not in _FILLER and t not in _NEGATORS]
    if not words:                       # Nothing but filler: keep it literal
        words = tokens
    if any(w in ("shell", "shellless") for w in words):
        words = [w for w in words if w != "egg"]       # A shell is always an egg shell
    unique = tuple(dict.fromkeys(words))
    return Phrase(text=text, words=unique, negative=negative)


def variants(text: str) -> list[Phrase]:
    """The phrase itself, followed by its equivalents."""
    return [compile_phrase(t) for t in (text, *EQUIVALENTS.get(text, ()))]


def build_vocabulary(phrases: list[str]) -> frozenset[str]:
    """Every word that can be part of a sign, used to find the scope of a negation."""
    words = {w for text in phrases for phrase in variants(text) for w in phrase.words}
    return frozenset(words | _NOUNS | _DESCRIPTORS)


def parse(text: str, vocabulary: frozenset[str]) -> ParsedText:
    """Tokenise a farmer's text and mark what it denies."""
    parsed = ParsedText(raw=text)
    segment: list[str] = []
    for token in [*_tokenise(text), BREAK]:
        if token != BREAK:
            segment.append(token)
            continue
        if segment:
            parsed.segments.append(segment)
            parsed.negated.append(_mark_negation(segment, vocabulary))
        segment = []

    # "They were coughing but stopped": the contrast split the sign from the stop.
    for i in range(1, len(parsed.segments)):
        current = [w for w in parsed.segments[i] if w not in _FILLER and w not in _TIME_WORDS]
        if current and all(w in _ENDED for w in current):
            previous = parsed.segments[i - 1]
            signs = [k for k, w in enumerate(previous) if w in vocabulary
                     and w not in _NEGATION_BRIDGE and w not in _TIME_WORDS]
            if signs:
                last = signs[-1]
                parsed.negated[i - 1][last] = True
                if last > 1 and previous[last - 1] == "and" and _is_ing_pair(previous, last - 2, last):
                    parsed.negated[i - 1][last - 2] = True
    return parsed


def _belongs_together(tokens: list[str], left: int, right: int, wanted: tuple[str, ...]) -> bool:
    """Check that two matched words describe the same thing."""
    gap = tokens[left + 1:right]
    unknown = [w for w in gap if w not in _FILLER and w not in _CONJUNCTIONS and w not in wanted
               and w not in _NOUNS and w not in _DESCRIPTORS and not w.isdigit()]
    if len(unknown) > 3:
        return False

    joins = [k for k in range(left + 1, right) if tokens[k] in _CONJUNCTIONS]
    if not joins:
        return True

    first, second = tokens[left], tokens[right]
    if first in _NOUNS and second in _NOUNS:
        # "comb and wattles" yes, "combs are fine and wattles" no
        return not any(w in _DESCRIPTORS for w in tokens[left + 1:joins[-1]])

    before = tokens[left + 1:joins[-1]]
    after_join = tokens[joins[-1] + 1]
    noun_between = any(w in _NOUNS and w not in wanted for w in before)

    if first in _NOUNS and second in _DESCRIPTORS:
        # "combs are fine and wattles blue": the comb already has its description
        described = any(w in _DESCRIPTORS or w in _AUXILIARIES for w in before)
        noun_after = any(w in _NOUNS and w not in wanted for w in tokens[joins[-1] + 1:right])
        if described and noun_after:
            return False
        # "wattles, blue comb": the description belongs to the next noun
        following = [w for w in tokens[right + 1:right + 3] if w not in _FILLER]
        linked = any(w in _AUXILIARIES for w in gap)
        return linked or not (following and following[0] in _NOUNS)

    # Description first: "swollen wattles and comb" yes, "swollen and the comb" no
    if after_join in _DETERMINERS or after_join.isdigit():
        return False
    if second in _NOUNS or second == "death":
        if after_join == second and not noun_between:
            return False
        if right + 1 < len(tokens) and tokens[right + 1] in _AUXILIARIES:
            return False
    return True


def find(phrase: Phrase, text: ParsedText) -> str | None:
    """
    Look for a phrase in a parsed text.

    Returns "present", "denied" or None. When a text both reports and denies a
    sign, the report wins.
    """
    denied = False
    size = len(phrase.words)
    for tokens, negated in zip(text.segments, text.negated):
        positions = [[i for i, t in enumerate(tokens) if t == word][:6] for word in phrase.words]
        if not all(positions):
            continue
        for combination in product(*positions):
            places = sorted(combination)
            if places[-1] - places[0] > size + 9:
                continue
            if not all(_belongs_together(tokens, a, b, phrase.words) for a, b in zip(places, places[1:])):
                continue
            if any(negated[i] for i in places):
                denied = True
            elif not phrase.negative:
                return "present"
    if phrase.negative:
        return "present" if denied else None
    return "denied" if denied else None


# ── Disease names ─────────────────────────────────────────────────

_NOT_BIRD_FLU = re.compile(
    r"\b(?:the|this|your|an)\s+AI\b|\bAI\s+(?:consultation|model|tool|app|assistant|system|say|said|tell|told|chat)", re.I)


def mentions_alias(alias: str, raw: str) -> bool:
    """
    Check whether a disease name or abbreviation is written in the text.

    Two-letter abbreviations must be in capitals. In lower case they are far more
    often units or ordinary words ("50 mg", "3 ft").
    """
    name = re.escape(alias.strip())
    if len(alias) <= 2:
        if alias == "AI" and _NOT_BIRD_FLU.search(raw):
            return False
        return re.search(rf"(?<!\d)(?<!\d )\b{name}\b", raw) is not None
    return re.search(rf"\b{name}\b", raw, re.I) is not None


# ── Danger signs ──────────────────────────────────────────────────

def reports_many_or_sudden_deaths(text: ParsedText) -> bool:
    """True when the text reports sudden deaths, or a number of deaths above one."""
    sudden = compile_phrase("sudden death")
    if find(sudden, text) == "present":
        return True
    for tokens, negated in zip(text.segments, text.negated):
        for i, token in enumerate(tokens):
            if token != "death" or negated[i]:
                continue
            nearby = tokens[max(0, i - 6):i + 4]
            if (any(w.isdigit() and int(w) > 1 for w in nearby) or _NUMBER_WORDS & set(nearby)
                    or "many" in nearby or "several" in nearby):
                return True
    return False
