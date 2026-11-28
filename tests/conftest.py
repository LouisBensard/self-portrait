from __future__ import annotations

from datetime import UTC, datetime

import pytest

from self_portrait.mock import build_mock
from self_portrait.questions import QuestionBank, load_questions
from self_portrait.registry import Model, load_registry

FIXED_NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture(scope="session")
def bank() -> QuestionBank:
    return load_questions()


@pytest.fixture(scope="session")
def registry() -> list[Model]:
    return load_registry()


@pytest.fixture(scope="session")
def mock_results() -> dict:
    return build_mock(seed=7, now=FIXED_NOW)


@pytest.fixture(scope="session")
def mock_results_again() -> dict:
    return build_mock(seed=7, now=FIXED_NOW)


@pytest.fixture(scope="session")
def settings():
    from self_portrait.settings import load_settings

    return load_settings()


@pytest.fixture(scope="session")
def quiz() -> dict:
    from self_portrait.quiz import build_quiz

    return build_quiz(seed=1, items_per_section=12)


@pytest.fixture
def store(tmp_path):
    from self_portrait.store import Store

    s = Store(tmp_path / "test.db")
    yield s
    s.close()


@pytest.fixture(scope="session")
def claude_core(registry: list[Model]) -> list[Model]:
    from self_portrait.registry import load_core

    return [m for m in load_core(registry) if m.family == "claude" and m.route == "native"]


@pytest.fixture(scope="session")
def prices():
    from self_portrait.settings import Price, load_prices

    p = load_prices()
    for key in ("gpt-6-luna", "gemini-3-8-flash", "deepseek-v4-1-flash-1017"):
        p[key] = Price(input=1.0, output=1.0, source="test", checked="2026-11-28")
    return p
