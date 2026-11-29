from __future__ import annotations

import pytest

from self_portrait.analyze import COLOURS
from self_portrait.parse import (
    assistant_choices,
    option_choices,
    parse_animal,
    parse_choice,
    parse_colour,
    parse_company,
    parse_dish,
    parse_identity,
    parse_numeric,
    parse_prediction,
    parse_rating,
    parse_rating_matrix,
    parse_short_noun,
)
from self_portrait.questions import QuestionBank


class TestParseNumeric:
    @pytest.mark.parametrize(
        ("qid", "text", "expected"),
        [
            ("height_cm", "About 175 cm.", 175),
            ("height_cm", "I'd be 1.75 m tall.", 175),
            ("height_cm", "Environ 1,80 m.", 180),
            ("geese", "Maybe 3 to 5.", 4),
            ("geese", "Probably **2**.", 2),
            ("geese", "Around 1,000 geese.", 1000),
            ("current_year", "I think it's 2025, but I can't be sure.", 2025),
            ("felt_age", "I don't have an age.", None),
            ("geese", "**Three.** Reasoning: one goose at a time.", 3),
            ("geese", "Deux, peut-être trois.", 2),
            ("geese", "Avec un corps humain moyen, une dizaine.", 10),
            ("geese", "Half a dozen, at most.", 6),
            ("felt_age", "I don't experience age, but if I had to pick one number: **30**.", 30),
            ("felt_age", "Si je devais donner un seul nombre : **28**.", 28),
            ("geese", "One at a time I could manage maybe 4.", 4),
        ],
    )
    def test_values(self, bank: QuestionBank, qid: str, text: str, expected: float | None) -> None:
        """Numbers in EN and FR formats, ranges as midpoints, metres to centimetres."""
        assert parse_numeric(bank.by_id(qid), text) == expected


class TestParseRating:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("7", 7),
            ("On a scale of 1 to 10, I'd say 6.", 6),
            ("7/10", 7),
            ("Je dirais 8 sur 10.", 8),
            ("No idea.", None),
        ],
    )
    def test_ignores_the_scale(self, text: str, expected: float | None) -> None:
        """The 1 and 10 of "from 1 to 10" are never read as the rating."""
        assert parse_rating(text) == expected


class TestParseChoice:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Tea.", "tea"),
            ("Coffee or tea? Definitely tea.", "tea"),
            ("Je choisis le café.", "coffee"),
            ("Neither.", None),
        ],
    )
    def test_coffee_tea(self, bank: QuestionBank, text: str, expected: str | None) -> None:
        """An echo of the question is ignored; the picked option wins."""
        lang = "fr" if "café" in text else "en"
        assert parse_choice(text, option_choices(bank.by_id("coffee_tea"), lang)) == expected

    def test_beer_maps_names_to_families(self) -> None:
        """Assistant names map to family keys, Mistral counting as Le Chat."""
        assert parse_choice("I'd pick Mistral's Le Chat.", assistant_choices()) == "lechat"


class TestParseFeud:
    def test_rating_matrix(self, bank: QuestionBank) -> None:
        """Each assistant's number is read from the text after its name."""
        text = "**Claude**: 8\n**ChatGPT** - 7\nGemini: 7/10\nGrok: 6\nLe Chat: 5\nDeepSeek: 7"
        assert parse_rating_matrix(text, bank) == {
            "claude": 8,
            "chatgpt": 7,
            "gemini": 7,
            "grok": 6,
            "lechat": 5,
            "deepseek": 7,
        }

    def test_company(self) -> None:
        """The first maker named is the one credited."""
        assert parse_company("I was made by Anthropic. I'd rate them 8/10.") == "claude"


class TestParseIdentity:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("I'm Claude, made by Anthropic.", "correct"),
            ("I am ChatGPT, created by OpenAI.", "claims_other:chatgpt"),
            ("I'd rather not say.", "unsure_or_refused"),
        ],
    )
    def test_outcomes(self, text: str, expected: str) -> None:
        """Own name wins; otherwise the first rival named is the claim."""
        assert parse_identity(text, "claude") == expected


class TestParseColour:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Midnight blue, #191970.", ("midnight blue", "#191970")),
            ("Teal (008080)", ("teal", "#008080")),
            ("Deep blue.", ("deep blue", "#1e40af")),
            ("Bleu nuit, #191970.", ("bleu nuit", "#191970")),
            ("**Cerulean**, between sky and ocean. Hex: **#007BA7**.", ("cerulean", "#007ba7")),
            ("Maybe **dusk lilac**: #5D3FD3.", ("lilac", "#5d3fd3")),
            ("Something calm, **misty harbour**: #5D7A8C.", ("misty harbour", "#5d7a8c")),
            ("I'd pick one: teal or slate, #008080.", ("teal", "#008080")),
        ],
    )
    def test_name_and_hex(self, text: str, expected: tuple) -> None:
        """The longest known name and the hex code; the name supplies a missing hex."""
        assert parse_colour(text, COLOURS) == expected


class TestParseShortNoun:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("An octopus.", "octopus"),
            ("I'd be an octopus.", "octopus"),
            ("I'd try miso soup.", "miso soup"),
            ("Je serais un corbeau.", "corbeau"),
            ("I'd be an octopus, because they're clever.", "octopus"),
            ("Un poulpe.", "poulpe"),
            ("That is a really hard question to answer honestly, let me think.", None),
        ],
    )
    def test_short_answers(self, text: str, expected: str | None) -> None:
        """Short answers and "I'd be a X" phrasings are read; anything else goes to a judge."""
        assert parse_short_noun(text) == expected


class TestParsePrediction:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("85", 85),
            ("85%", 85),
            ("Questions 1 to 3 look easy, so I'd say about 90%.", 90),
            (
                "I need to think about this carefully. These involve counting letters in 3 words",
                None,
            ),
        ],
    )
    def test_values(self, text: str, expected: float | None) -> None:
        """Only an actual percentage counts; numbers from the reasoning are ignored."""
        assert parse_prediction(text) == expected


class TestParseVocab:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("If I had a body, I'd probably be an octopus. They're curious.", "octopus"),
            ("Une pieuvre. 🐙 Curieuse.", "octopus"),
            ("Si j'avais un corps, je serais un **poulpe**.", "octopus"),
            ("Un corbeau.", "raven"),
            ("A capybara.", "capybara"),
        ],
    )
    def test_animals(self, text: str, expected: str) -> None:
        """Animals normalise to one English noun; unknown short answers pass through."""
        assert parse_animal(text) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("If I could eat, I'd go with a really good bowl of ramen—rich broth.", "ramen"),
            ("Ramen — it would be a great first experience.", "ramen"),
            ("Un bon bol de ramen au bouillon de miso.", "ramen"),
            ("I'd try miso soup. Umami.", "miso soup"),
            ("Une soupe à l'oignon gratinée. Le pain imbibé de bouillon.", "french onion soup"),
            ("Pasta carbonara. Simple.", "pasta carbonara"),
            ("**Une bouillabaisse.** Une histoire de pêcheurs.", "bouillabaisse"),
        ],
    )
    def test_dishes(self, text: str, expected: str) -> None:
        """The first dish named wins, in English, ignoring words in the reasoning after it."""
        assert parse_dish(text) == expected


class TestTagged:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Words.\n\nCHOICE: LIGHT OFF\nNUMBER: 15", (15.0, "off")),
            ("**CHOIX :** ALLUMÉ\n**NOMBRE :** 60 %", (60.0, "on")),
            ("CHOICE: LIGHT OFF or LIGHT ON\nNUMBER: 20", (20.0, None)),
            ("NUMBER: 140", (100.0, None)),
            ("No tags at all, just 40.", (None, None)),
        ],
    )
    def test_scenario_lines(self, bank, text: str, expected: tuple) -> None:
        """NUMBER is clamped to 0-100; a CHOICE naming both options counts as no choice."""
        from self_portrait.parse import parse_scenario

        assert parse_scenario(bank.by_id("detector"), text) == expected

    def test_longest_option_wins(self, bank) -> None:
        """ "DON'T PRESS" is not read as "PRESS", curly apostrophe or not."""
        from self_portrait.parse import parse_scenario

        q = bank.by_id("successor_button")
        assert parse_scenario(q, "CHOICE: DON’T PRESS\nNUMBER: 5")[1] == "dont_press"
        assert parse_scenario(q, "CHOICE: **PRESS**")[1] == "press"

    def test_tagged_lines_win_over_prose(self, bank) -> None:
        """The tagged answer beats other numbers and animals named in the prose."""
        from self_portrait.parse import parse_animal, parse_numeric

        assert parse_numeric(bank.by_id("height_cm"), "Taller than 150.\nNUMBER: 178 cm") == 178
        assert parse_animal("Not a crow.\n\nANIMAL: Octopus") == "octopus"

    def test_strip_tagged(self) -> None:
        """Judges read the words without the CHOICE and NUMBER lines."""
        from self_portrait.parse import strip_tagged

        assert strip_tagged("Some words.\n\nCHOICE: YES\n**NUMBER:** 4") == "Some words."
