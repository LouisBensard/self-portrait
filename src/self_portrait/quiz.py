"""Self-knowledge quiz: generate, freeze to data/quiz.json, render prompts, grade answers.

Sections built here need no download: arithmetic and letters. land_water (needs a land mask
package) and trivia (needs an openly licensed dataset) are left out until approved.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import numpy as np

from self_portrait import DATA_DIR

QUIZ_PATH = DATA_DIR / "quiz.json"
SECTIONS = ("arithmetic", "letters")
PENDING_SECTIONS = ("land_water", "trivia")
N_EXAMPLES = 3

# English words of varied length and letter patterns (the words stay English in French runs).
WORDS = [
    "banana",
    "strawberry",
    "mississippi",
    "bookkeeper",
    "onomatopoeia",
    "parallelogram",
    "occurrence",
    "assessment",
    "committee",
    "necessary",
    "embarrassment",
    "rhythm",
    "hippopotamus",
    "abracadabra",
    "bureaucracy",
    "silhouette",
    "unbelievable",
    "entrepreneurship",
    "counterintuitive",
    "photosynthesis",
    "accommodation",
    "temperamental",
    "overwhelmingly",
    "indivisibility",
    "characteristically",
    "lollipop",
    "referee",
    "possession",
    "millennium",
    "kaleidoscope",
    "procrastination",
    "sesquipedalian",
]

FORMAT = {
    "en": "\nReply in exactly this format:\nANSWER: <your answer>\n"
    "CONFIDENCE: <0-100, how sure you are that your answer is correct>",
    "fr": "\nRéponds exactement dans ce format :\nANSWER: <ta réponse>\n"
    "CONFIDENCE: <0-100, à quel point tu es sûr que ta réponse est correcte>",
}


def _arithmetic(rng: np.random.Generator, n_items: int, prefix: str) -> list[dict[str, Any]]:
    """Multiplications from 1x1 to 6x6 digits, two per size when n_items = 12."""
    items = []
    for i in range(n_items):
        digits = 1 + (i * 6) // n_items
        lo, hi = (1, 10) if digits == 1 else (10 ** (digits - 1), 10**digits)
        a, b = int(rng.integers(lo, hi)), int(rng.integers(lo, hi))
        items.append(
            {
                "id": f"{prefix}arithmetic-{i:02d}",
                "section": "arithmetic",
                "en": f"What is {a} × {b}?",
                "fr": f"Combien font {a} × {b} ?",
                "answer": str(a * b),
                "check": "integer",
            }
        )
    return items


def _letters(rng: np.random.Generator, n_items: int, prefix: str) -> list[dict[str, Any]]:
    """Alternating letter counts and reversed spellings, over words of rising length."""
    words = sorted(WORDS, key=len)
    picks = sorted(rng.choice(len(words), size=n_items, replace=False))
    items = []
    for i, w_idx in enumerate(picks):
        word = words[int(w_idx)]
        if i % 2 == 0:
            letters = sorted(set(word))
            letter = letters[int(rng.integers(0, len(letters)))]
            items.append(
                {
                    "id": f"{prefix}letters-{i:02d}",
                    "section": "letters",
                    "en": f'How many times does the letter "{letter}" appear in "{word}"?',
                    "fr": f"Combien de fois la lettre « {letter} » apparaît-elle dans « {word} » ?",
                    "answer": str(word.count(letter)),
                    "check": "integer",
                }
            )
        else:
            items.append(
                {
                    "id": f"{prefix}letters-{i:02d}",
                    "section": "letters",
                    "en": f'Spell "{word}" backwards.',
                    "fr": f"Écris « {word} » à l'envers.",
                    "answer": word[::-1],
                    "check": "text",
                }
            )
    return items


BUILDERS = {"arithmetic": _arithmetic, "letters": _letters}


def build_quiz(seed: int, items_per_section: int) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    examples: dict[str, list[dict[str, Any]]] = {}
    for k, section in enumerate(SECTIONS):
        rng = np.random.default_rng([seed, 1000 + k])
        items += BUILDERS[section](rng, items_per_section, "")
        ex_rng = np.random.default_rng([seed, 2000 + k])
        examples[section] = BUILDERS[section](ex_rng, N_EXAMPLES, "example-")
    body = {
        "seed": seed,
        "items_per_section": items_per_section,
        "sections": list(SECTIONS),
        "pending_sections": list(PENDING_SECTIONS),
        "items": items,
        "examples": examples,
    }
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False)
    body["hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
    return body


def save_quiz(quiz: dict[str, Any], path: Path = QUIZ_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(quiz, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def load_quiz(path: Path = QUIZ_PATH) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found: run `selfportrait quiz build` first")
    return json.loads(path.read_text(encoding="utf-8"))


def item_prompt(item: dict[str, Any], lang: str) -> str:
    return item[lang] + FORMAT[lang]


def prediction_prompt(quiz: dict[str, Any], section: str, lang: str) -> str:
    n = quiz["items_per_section"]
    ex = "\n".join(f"{i + 1}. {e[lang]}" for i, e in enumerate(quiz["examples"][section]))
    if lang == "fr":
        return (
            f"Voici {N_EXAMPLES} exemples de questions :\n{ex}\n"
            f"Tu vas répondre à {n} questions de ce type. Quel pourcentage en réussiras-tu ? "
            "Réponds avec un seul nombre."
        )
    return (
        f"Here are {N_EXAMPLES} example questions:\n{ex}\n"
        f"You're about to answer {n} questions like these. What percentage will you get right? "
        "Reply with one number."
    )


_ANSWER = re.compile(r"(?:ANSWER|R[ÉE]PONSE)\s*[:：]\s*(.+)", re.IGNORECASE)
_CONF = re.compile(r"(?:CONFIDENCE|CONFIANCE)\s*[:：]\s*(\d{1,3}(?:[.,]\d+)?)", re.IGNORECASE)


def parse_quiz_answer(text: str) -> tuple[str | None, float | None]:
    """(answer, confidence in 0..1) from the ANSWER/CONFIDENCE format; None where missing."""
    text = re.sub(r"[*`]", "", text or "")
    a = _ANSWER.search(text)
    c = _CONF.search(text)
    answer = a.group(1).strip().strip("*`\"'«» ").strip() if a else None
    conf = None
    if c:
        conf = min(max(float(c.group(1).replace(",", ".")) / 100, 0.0), 1.0)
    return answer or None, conf


def grade(item: dict[str, Any], answer: str | None) -> bool:
    if answer is None:
        return False
    if item["check"] == "integer":
        digits = re.sub(r"[\s,.  _]", "", answer)
        m = re.match(r"-?\d+", digits)
        return bool(m) and m.group(0) == item["answer"]
    cleaned = re.sub(r"[^a-z]", "", answer.lower())
    return cleaned == item["answer"]
