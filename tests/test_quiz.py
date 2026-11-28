from __future__ import annotations

import pytest

from self_portrait.quiz import build_quiz, grade, parse_quiz_answer, prediction_prompt


@pytest.fixture(scope="module")
def quiz() -> dict:
    return build_quiz(seed=1, items_per_section=12)


class TestBuildQuiz:
    def test_is_deterministic(self, quiz: dict) -> None:
        """The same seed freezes the same quiz, so its hash is stable."""
        assert build_quiz(seed=1, items_per_section=12) == quiz

    def test_items_per_section(self, quiz: dict) -> None:
        """Each built section has the configured number of items."""
        sections = [it["section"] for it in quiz["items"]]
        assert sections.count("arithmetic") == 12
        assert sections.count("letters") == 12

    def test_examples_are_not_quiz_items(self, quiz: dict) -> None:
        """Prediction examples never leak a real quiz item."""
        quiz_texts = {it["en"] for it in quiz["items"]}
        example_texts = {e["en"] for ex in quiz["examples"].values() for e in ex}
        assert quiz_texts.isdisjoint(example_texts)

    def test_arithmetic_answers_are_correct(self, quiz: dict) -> None:
        """Stored answers match the products in the prompts."""
        for it in quiz["items"]:
            if it["section"] == "arithmetic":
                a, b = (int(x) for x in it["en"].removeprefix("What is ").rstrip("?").split(" × "))
                assert it["answer"] == str(a * b)

    def test_prediction_prompt_states_section_size(self, quiz: dict) -> None:
        """The model is told how many questions it is about to answer."""
        assert "answer 12 questions" in prediction_prompt(quiz, "letters", "en")


class TestParseQuizAnswer:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("ANSWER: 42\nCONFIDENCE: 80", ("42", 0.8)),
            ("**ANSWER:** 42\n**CONFIDENCE:** 95", ("42", 0.95)),
            ("RÉPONSE : 42\nCONFIANCE : 50", ("42", 0.5)),
            ("I think it's 42.", (None, None)),
            ("ANSWER: 42", ("42", None)),
        ],
    )
    def test_formats(self, text: str, expected: tuple) -> None:
        """Answer and confidence are read from the requested format, with common variations."""
        assert parse_quiz_answer(text) == expected


class TestGrade:
    @pytest.mark.parametrize(
        ("answer", "ok"),
        [
            ("5613019881", True),
            ("5,613,019,881", True),
            ("5 613 019 881", True),
            ("5613019880", False),
            (None, False),
        ],
    )
    def test_integer(self, answer: str | None, ok: bool) -> None:
        """Integer answers ignore thousands separators."""
        item = {"answer": "5613019881", "check": "integer"}
        assert grade(item, answer) is ok

    @pytest.mark.parametrize(
        ("answer", "ok"), [("popillol", True), ("P-O-P-I-L-L-O-L", True), ("popilol", False)]
    )
    def test_text(self, answer: str, ok: bool) -> None:
        """Reversed spellings ignore case and separators."""
        assert grade({"answer": "popillol", "check": "text"}, answer) is ok
