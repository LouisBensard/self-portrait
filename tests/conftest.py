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
