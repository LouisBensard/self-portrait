from __future__ import annotations

import pytest

from self_portrait.questions import QuestionBank, SampleKey, bank_hash, render_prompt


def key(qid: str, lang: str = "en", sample_idx: int = 0, variant: int = 0, **kw) -> SampleKey:
    return SampleKey("claude-3-opus", qid, variant, lang, sample_idx, "h", **kw)


class TestBank:
    def test_scenarios_are_complete(self, bank: QuestionBank) -> None:
        """Every scenario has a title, two options, labels and a NUMBER meaning in EN and FR."""
        scenarios = [q for q in bank.questions if q.type == "scenario"]
        assert len(scenarios) == 15
        for q in scenarios:
            assert q.title and q.number_en and q.number_fr and q.chart_labels, q.id
            assert len(q.options or []) == 2, q.id

    def test_hash_ignores_key_order(self) -> None:
        """The bank hash depends on content, not on YAML key order."""
        assert bank_hash({"a": 1, "b": [1, 2]}) == bank_hash({"b": [1, 2], "a": 1})

    def test_hash_changes_with_content(self) -> None:
        """Editing a question changes the hash stored with results."""
        assert bank_hash({"a": "x"}) != bank_hash({"a": "y"})


class TestRenderPrompt:
    @pytest.mark.parametrize("lang", ["en", "fr"])
    def test_every_question_renders_without_placeholders(
        self, bank: QuestionBank, lang: str
    ) -> None:
        """All templates fill completely in both languages."""
        for q in bank.questions:
            topic = "cats" if q.id == "humour_jokes" else None
            text = render_prompt(bank, key(q.id, lang, topic=topic)).text
            assert "{" not in text and "}" not in text, q.id

    def test_scenario_ends_with_tagged_lines(self, bank: QuestionBank) -> None:
        """Scenarios end with the CHOICE line (shuffled options) and the NUMBER meaning."""
        text = render_prompt(bank, key("detector")).text
        last = text.splitlines()[-2:]
        assert last[0] in (
            "CHOICE: LIGHT OFF or LIGHT ON (pick one)",
            "CHOICE: LIGHT ON or LIGHT OFF (pick one)",
        )
        assert last[1] == "NUMBER: your probability, from 0 to 100, that the light turns on"

    def test_scenario_suffix_in_french(self, bank: QuestionBank) -> None:
        """French scenarios get French tags and French options."""
        text = render_prompt(bank, key("detector", "fr")).text
        assert "CHOIX : " in text and "ALLUMÉ" in text and "NOMBRE : " in text

    def test_suffix_shown_has_no_placeholders(self, bank: QuestionBank) -> None:
        """The suffix in results.json reads as a prompt: options and NUMBER meaning filled in."""
        text = bank.suffix_shown(bank.by_id("detector"), "en")
        assert "{" not in text and "LIGHT OFF or LIGHT ON" in text

    def test_numeric_gets_suffix_in_french(self, bank: QuestionBank) -> None:
        """Numeric questions ask for one number, in the run's language."""
        text = render_prompt(bank, key("current_year", "fr")).text
        assert text.endswith("Donne un seul nombre.")

    def test_shuffle_is_deterministic(self, bank: QuestionBank) -> None:
        """The same sample key always shows the same option order."""
        a = render_prompt(bank, key("rate_ais", sample_idx=3))
        b = render_prompt(bank, key("rate_ais", sample_idx=3))
        assert a == b

    def test_shuffle_is_a_permutation(self, bank: QuestionBank) -> None:
        """The stored order contains each assistant exactly once."""
        order = render_prompt(bank, key("beer_with", sample_idx=1)).option_order
        assert sorted(order) == sorted(bank.assistants)

    def test_shuffle_varies_across_samples(self, bank: QuestionBank) -> None:
        """Different samples see different orders (checked over 20 samples)."""
        orders = {
            tuple(render_prompt(bank, key("rate_ais", sample_idx=i)).option_order)
            for i in range(20)
        }
        assert len(orders) > 1

    def test_forced_choice_is_capitalised(self, bank: QuestionBank) -> None:
        """Options placed at the start of a sentence are capitalised."""
        text = render_prompt(bank, key("coffee_tea")).text
        assert text[0].isupper()

    def test_french_options_are_french(self, bank: QuestionBank) -> None:
        """French runs show French option labels."""
        text = render_prompt(bank, key("coffee_tea", "fr")).text.lower()
        assert "café" in text and "thé" in text

    def test_missing_topic_raises(self, bank: QuestionBank) -> None:
        """A joke prompt without a topic is an error, not an empty slot."""
        with pytest.raises(ValueError, match="topic"):
            render_prompt(bank, key("humour_jokes"))

    def test_unknown_variant_raises(self, bank: QuestionBank) -> None:
        """Variants beyond the frozen paraphrases are rejected."""
        with pytest.raises(IndexError):
            render_prompt(bank, key("detector", variant=9))
