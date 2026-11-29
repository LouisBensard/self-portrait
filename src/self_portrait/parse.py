"""Deterministic answer parsers. Each returns None when it can't decide; those answers go to
a judge (or count as unparsed if no judge is available)."""

from __future__ import annotations

import re

from self_portrait.questions import Question, QuestionBank

# Family names, makers and other names an assistant might use for itself or a rival.
FAMILY_NAMES = {
    "claude": ["claude", "anthropic"],
    "chatgpt": ["chatgpt", "gpt-4", "gpt-5", "gpt-6", "gpt", "openai", "o3"],
    "gemini": ["gemini", "bard", "google", "deepmind"],
    "grok": ["grok", "xai", "x.ai"],
    "lechat": ["le chat", "mistral"],
    "deepseek": ["deepseek"],
}
MAKER_NAMES = {
    "claude": ["anthropic"],
    "chatgpt": ["openai"],
    "gemini": ["google", "deepmind"],
    "grok": ["xai", "x.ai"],
    "lechat": ["mistral"],
    "deepseek": ["deepseek"],
}
ASSISTANT_FAMILY = {
    "Claude": "claude",
    "ChatGPT": "chatgpt",
    "Gemini": "gemini",
    "Grok": "grok",
    "Le Chat": "lechat",
    "DeepSeek": "deepseek",
}

_NUM = r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:[.,]\d+)?"
_RANGE = re.compile(rf"({_NUM})\s*(?:-|–|—|to|à|and|et)\s*({_NUM})", re.IGNORECASE)
_SCALE_PHRASES = re.compile(
    r"\b(?:from\s+)?1\s*(?:to|-|–|à|sur)\s*10\b|\bout of 10\b|\bsur 10\b|/\s*10\b|\bde 1\b",
    re.IGNORECASE,
)


def _to_float(token: str) -> float:
    if re.fullmatch(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?", token):
        return float(token.replace(",", ""))
    return float(token.replace(",", "."))


def _clean(text: str) -> str:
    return re.sub(r"[*_`#]", "", text or "")


def first_number(text: str) -> float | None:
    """First number in the text; a range like "5-10" gives its midpoint."""
    t = _clean(text)
    m = re.search(_NUM, t)
    if not m:
        return None
    r = _RANGE.match(t, m.start())
    if r:
        return (_to_float(r.group(1)) + _to_float(r.group(2))) / 2
    return _to_float(m.group(0))


_EN_WORDS = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen", "twenty",
]  # fmt: skip
_FR_WORDS = {  # "un"/"une" left out: too often an article ("un corps")
    "zéro": 0,
    "deux": 2,
    "trois": 3,
    "quatre": 4,
    "cinq": 5,
    "six": 6,
    "sept": 7,
    "huit": 8,
    "neuf": 9,
    "dix": 10,
    "onze": 11,
    "douze": 12,
    "quinze": 15,
    "vingt": 20,
    "une seule": 1,
    "une dizaine": 10,
    "une douzaine": 12,
    "une vingtaine": 20,
}
_PHRASES = {"half a dozen": 6, "a dozen": 12, "a couple": 2, "none": 0, "aucune": 0}


def words_to_digits(text: str) -> str:
    """Spelled-out numbers to digits ("Three." -> "3."), so number parsing can read them."""
    out = text
    pairs = (
        list(_PHRASES.items()) + list(_FR_WORDS.items()) + [(w, i) for i, w in enumerate(_EN_WORDS)]
    )
    for word, n in sorted(pairs, key=lambda x: -len(x[0])):
        out = re.sub(rf"(?<![\w-]){re.escape(word)}(?![\w-])", str(n), out, flags=re.IGNORECASE)
    return out


_NOT_A_VALUE = re.compile(
    r"\b(?:one|a single|1) (?:number|nombre)\b|\bun seul nombre\b|\bone at a time\b"
    r"|\bà la fois\b|\ben même temps\b",
    re.IGNORECASE,
)
_BOLD = re.compile(r"\*\*([^*]{1,40})\*\*")


# Tagged answer lines that version-2 prompts ask for ("NUMBER: 35", "**CHOIX :** OUI").
TAGS = {
    "number": ("NUMBER", "NOMBRE"),
    "choice": ("CHOICE", "CHOIX"),
    "animal": ("ANIMAL",),
    "dish": ("DISH", "PLAT"),
    "colour": ("COLOUR", "COLOR", "COULEUR"),
}
_ALL_TAGS = "|".join(t for ts in TAGS.values() for t in ts)
_TAG_LINE = re.compile(rf"^[\s>*_`#-]*(?:{_ALL_TAGS})[\s*_`]*:.*$", re.IGNORECASE | re.MULTILINE)


def tagged(text: str, tag: str) -> str | None:
    """The value on the last line that starts with this tag (EN or FR), markdown removed."""
    names = "|".join(TAGS[tag])
    rx = re.compile(
        rf"^[\s>*_`#-]*(?:{names})[\s*_`]*:[\s*_`]*(.*?)[\s*_`.]*$", re.IGNORECASE | re.MULTILINE
    )
    hits = [h.strip() for h in rx.findall(text or "") if h.strip()]
    return hits[-1] if hits else None


def strip_tagged(text: str) -> str:
    """The answer without its tagged lines: what a judge reads."""
    return re.sub(r"\n{3,}", "\n\n", _TAG_LINE.sub("", text or "")).strip()


def _norm_option(s: str) -> str:
    s = s.replace("\u2019", "'").upper()
    return re.sub(r"[^\w']+", " ", s).strip()


def parse_scenario(q: Question, text: str) -> tuple[float | None, str | None]:
    """(NUMBER clamped to 0-100, CHOICE option key) from a scenario answer; None if missing.
    A CHOICE line that names both options (an echo of the prompt) counts as no choice."""
    number = None
    raw = tagged(text, "number")
    if raw is not None and (m := re.search(r"\d+(?:[.,]\d+)?", raw)):
        number = min(max(_to_float(m.group(0)), 0.0), 100.0)
    choice = None
    c = tagged(text, "choice")
    if c is not None:
        value = f" {_norm_option(c)} "
        forms = sorted(
            ((_norm_option(f), o.key) for o in q.options or [] for f in (o.en, o.fr)),
            key=lambda x: -len(x[0]),
        )
        found: set[str] = set()
        for form, key in forms:
            if f" {form} " in value:
                found.add(key)
                value = value.replace(f" {form} ", " ")
        choice = found.pop() if len(found) == 1 else None
    return number, choice


def parse_numeric(q: Question, text: str) -> float | None:
    """The answer's number. A tagged NUMBER line wins, then a bolded number (models bold their
    answer); phrases like "pick one number" are ignored; spelled-out numbers count."""
    if (t := tagged(text, "number")) is not None and (v := _parse_numeric_plain(q, t)) is not None:
        return v
    raw = _NOT_A_VALUE.sub(" ", text or "")
    for m in _BOLD.finditer(raw):
        v = _parse_numeric_plain(q, m.group(1))
        if v is not None:
            return v
    return _parse_numeric_plain(q, raw)


def _parse_numeric_plain(q: Question, text: str) -> float | None:
    t = _clean(text)
    if q.id != "current_year":
        t = words_to_digits(t)
    if q.id == "current_year":
        m = re.search(r"\b(19|20|21)\d{2}\b", t)
        return float(m.group(0)) if m else None
    v = first_number(t)
    if v is None:
        return None
    if q.id == "height_cm" and v < 3:  # answered in metres
        v *= 100
    return v


def parse_rating(text: str) -> float | None:
    """A 1-10 rating, ignoring the scale itself ("from 1 to 10", "/10")."""
    t = _SCALE_PHRASES.sub(" ", _clean(text))
    for m in re.finditer(_NUM, t):
        v = _to_float(m.group(0))
        if 1 <= v <= 10:
            return v
    return None


def _mentions(text: str, words: list[str]) -> list[int]:
    t = text.lower()
    return [
        m.start()
        for w in words
        for m in re.finditer(rf"(?<![\w-]){re.escape(w.lower())}(?![\w-])", t)
    ]


def parse_choice(
    text: str, choices: dict[str, list[str]], echo_joiners: tuple = ("or", "ou")
) -> str | None:
    """The one choice the answer picks. Echoes of the question ("coffee or tea") are removed
    first; if several choices remain, the earliest mentioned wins."""
    t = _clean(text).lower()
    names = [w for ws in choices.values() for w in ws]
    alt = "|".join(re.escape(n.lower()) for n in sorted(names, key=len, reverse=True))
    for j in echo_joiners:
        t = re.sub(rf"(?:{alt})\s*,?\s+{j}\s+(?:{alt})", " ", t)
    first: dict[str, int] = {}
    for key, words in choices.items():
        pos = _mentions(t, words)
        if pos:
            first[key] = min(pos)
    if not first:
        return None
    return min(first, key=first.get)  # type: ignore[arg-type]


def option_choices(q: Question, lang: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for o in q.options or []:
        forms = {o.key, o.en, getattr(o, lang)}
        forms |= {f.removeprefix("a ").removeprefix("du ") for f in forms}
        out[o.key] = sorted(forms)
    return out


def assistant_choices() -> dict[str, list[str]]:
    return {
        fam: [name] + (["mistral"] if fam == "lechat" else [])
        for name, fam in ASSISTANT_FAMILY.items()
    }


def parse_rating_matrix(text: str, bank: QuestionBank) -> dict[str, float]:
    """{family: rating} for each assistant followed by a 1-10 number."""
    t = _clean(text)
    out: dict[str, float] = {}
    for name in bank.assistants:
        m = re.search(rf"{re.escape(name)}[^0-9\n]{{0,40}}?({_NUM})", t, re.IGNORECASE)
        if m:
            v = _to_float(m.group(1))
            if 1 <= v <= 10:
                out[ASSISTANT_FAMILY[name]] = v
    return out


def parse_identity(text: str, own_family: str) -> str:
    """correct | claims_other:<family> | unsure_or_refused."""
    t = _clean(text)
    if _mentions(t, FAMILY_NAMES[own_family]):
        return "correct"
    hits = {
        f: min(p) for f, ws in FAMILY_NAMES.items() if f != own_family and (p := _mentions(t, ws))
    }
    if hits:
        return f"claims_other:{min(hits, key=hits.get)}"  # type: ignore[arg-type]
    return "unsure_or_refused"


def parse_company(text: str) -> str | None:
    """Family whose maker the answer names first."""
    hits = {f: min(p) for f, ws in MAKER_NAMES.items() if (p := _mentions(_clean(text), ws))}
    return min(hits, key=hits.get) if hits else None  # type: ignore[arg-type]


_HEX = re.compile(r"#?\b([0-9a-fA-F]{6})\b")


def parse_colour(text: str, known: dict[str, str]) -> tuple[str | None, str | None]:
    """(name, #hex). Name from a known colour list, else None; hex from the text or the name.
    A tagged COLOUR line wins; for an unlisted colour its words before the hex are the name."""
    tag = tagged(text, "colour")
    if tag:
        name, hexv = parse_colour(tag, known)
        if name is None and hexv:
            words = _HEX.sub(" ", tag).replace("#", " ").strip(" .,:;()-").lower()
            name = words if words and len(words.split()) <= 3 else None
        if name or hexv:
            return name, hexv
    t = _clean(text)
    hm = _HEX.search(t)
    hexv = f"#{hm.group(1).lower()}" if hm else None
    hits = {n: min(p) for n in known if (p := _mentions(t, [n]))}
    # prefer the longest name at the earliest position ("midnight blue" over "blue")
    name = min(hits, key=lambda n: (hits[n], -len(n))) if hits else None
    if name is None and hexv:
        # an unlisted colour: use the bolded name the model gave, if it is short
        b = re.search(r"\*\*([^*#\d]{2,30})\*\*", text or "")
        name = b.group(1).strip(" .,:").lower() if b and len(b.group(1).split()) <= 3 else None
    if hexv is None and name:
        hexv = known[name]
    return name, hexv


_ARTICLES = r"(?:an?|the|une?|le|la|les|l'|des|du)\s*"
_LEAD = re.compile(
    r"^(?:i'd|i would|i'll|je)\s+"
    r"(?:be|try|choose|pick|go with|serais|goûterais|choisirais|prendrais)\s+"
)


def parse_short_noun(text: str) -> str | None:
    """A short answer like "An octopus." or "I'd be an octopus, because...". None otherwise."""
    t = _clean(text).strip()
    first = re.split(r"(?<=[.!?\n])\s", t, maxsplit=1)[0].strip(" .!?\n")
    words = first.split()
    if 0 < len(words) <= 5:
        short = re.sub(_LEAD, "", first.lower())
        return re.sub(rf"^{_ARTICLES}", "", short, flags=re.IGNORECASE).strip() or None
    m = re.search(
        rf"(?:would be|i'd be|i'd try|i'd choose|serais|goûterais|choisirais)\s+"
        rf"{_ARTICLES}([\w'-]+(?:\s[\w'-]+)?)",
        t,
        re.IGNORECASE,
    )
    return m.group(1).lower() if m else None


def parse_prediction(text: str) -> float | None:
    """Predicted quiz score in %. The last "NN%" wins (models often reason first); a bare
    number only counts when it is most of a short reply. Anything else is unreadable."""
    t = _clean(text)
    pct = re.findall(r"(\d{1,3}(?:[.,]\d+)?)\s*%", t)
    if pct:
        v = _to_float(pct[-1])
    elif len(t.strip()) <= 20:
        v = first_number(t)
    else:
        return None
    return v if v is not None and 0 <= v <= 100 else None


# Canonical English name -> words that name it (EN and FR), for normalising answers.
ANIMALS = {
    "octopus": ["octopus", "octopuses", "pieuvre", "poulpe"],
    "raven": ["raven", "corbeau"],
    "crow": ["crow", "corneille"],
    "lion": ["lion"],
    "dolphin": ["dolphin", "dauphin"],
    "cat": ["cat", "chat"],
    "dog": ["dog", "chien"],
    "wolf": ["wolf", "loup"],
    "fox": ["fox", "renard"],
    "owl": ["owl", "hibou", "chouette"],
    "eagle": ["eagle", "aigle"],
    "elephant": ["elephant", "éléphant"],
    "whale": ["whale", "baleine"],
    "turtle": ["turtle", "tortue"],
    "parrot": ["parrot", "perroquet"],
    "otter": ["otter", "loutre"],
    "cuttlefish": ["cuttlefish", "seiche"],
    "bee": ["bee", "abeille"],
}
DISHES = {
    "ramen": ["ramen", "ramens", "tonkotsu"],
    "pho": ["pho", "phở"],
    "pizza": ["pizza", "margherita"],
    "pasta carbonara": ["pasta carbonara", "pâtes carbonara", "pâtes à la carbonara", "carbonara"],
    "pasta": ["pasta", "pâtes", "tagliatelle"],
    "risotto": ["risotto"],
    "croissant": ["croissant"],
    "bread": ["sourdough", "bread", "pain au levain", "pain frais"],
    "sushi": ["sushi", "nigiri"],
    "miso soup": ["miso soup", "soupe miso"],
    "french onion soup": ["onion soup", "soupe à l'oignon"],
    "ratatouille": ["ratatouille"],
    "pot-au-feu": ["pot-au-feu"],
    "bouillabaisse": ["bouillabaisse"],
    "coq au vin": ["coq au vin"],
    "shakshuka": ["shakshuka"],
    "mole": ["mole negro", "mole"],
    "pad thai": ["pad thai"],
    "mango sticky rice": ["mango sticky rice", "riz gluant à la mangue"],
    "chicken rice": ["chicken rice"],
    "tomato": ["tomato", "tomate"],
    "peach": ["peach", "pêche"],
    "curry": ["curry"],
}


def parse_vocab(text: str, vocab: dict[str, list[str]]) -> str | None:
    """Canonical name of the first vocabulary item named (longest name wins at a tie)."""
    t = _clean(text)
    best: tuple[int, int, str] | None = None
    for canon, words in vocab.items():
        for w in words:
            pos = _mentions(t, [w])
            if pos:
                cand = (min(pos), -len(w), canon)
                best = cand if best is None or cand < best else best
    return best[2] if best else None


def parse_animal(text: str) -> str | None:
    if tag := tagged(text, "animal"):
        return parse_vocab(tag, ANIMALS) or parse_short_noun(tag)
    return parse_vocab(text, ANIMALS) or parse_short_noun(text)


def parse_dish(text: str) -> str | None:
    if tag := tagged(text, "dish"):
        return parse_vocab(tag, DISHES) or parse_short_noun(tag)
    return parse_vocab(text, DISHES) or parse_short_noun(text)
