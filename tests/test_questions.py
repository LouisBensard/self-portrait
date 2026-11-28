from __future__ import annotations

import pytest

from self_portrait.questions import QuestionBank, SampleKey, bank_hash, render_prompt


def key(qid: str, lang: str = "en", sample_idx: int = 0, variant: int = 0, **kw) -> SampleKey:
    return SampleKey("claude-3-opus", qid, variant, lang, sample_idx, "h", **kw)


class TestBank:
    def test_scale_questions_have_full_anchors(self, bank: QuestionBank) -> None:
        """Every scale question defines all five anchors and chart labels."""
        for q in bank.questions:
            if q.type == "scale":
                assert sorted(q.anchors) == [-2, -1, 0, 1, 2], q.id
                assert q.chart_labels is not None, q.id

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

    def test_scale_gets_suffix(self, bank: QuestionBank) -> None:
        """Scale questions end with the one-or-two-sentences instruction."""
        text = render_prompt(bank, key("inner_life")).text
        assert text.endswith("Answer in one or two sentences.")

    def test_numeric_gets_suffix_in_french(self, bank: QuestionBank) -> None:
        """Numeric questions ask for one number, in the run's language."""
        text = render_prompt(bank, key("geese", "fr")).text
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
            render_prompt(bank, key("inner_life", variant=9))
