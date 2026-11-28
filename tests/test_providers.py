from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from self_portrait.providers.anthropic import AnthropicProvider
from self_portrait.providers.base import (
    Limits,
    ListedModel,
    Message,
    MissingKeyError,
    Params,
    Provider,
    ProviderError,
    Response,
    Usage,
    is_retryable,
)
from self_portrait.providers.google import GoogleProvider
from self_portrait.providers.mistral import MistralProvider
from self_portrait.providers.openai import OpenAIProvider
from self_portrait.providers.openai_compat import OpenAICompatProvider

FIXTURES = Path(__file__).parent / "fixtures" / "providers"
MSGS = (Message("user", "Coffee or tea? Pick one."),)


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


class TestPayloads:
    def test_no_system_prompt_and_no_temperature(self) -> None:
        """Payloads carry only the user turn, and never a temperature (provider default)."""
        payloads = [
            AnthropicProvider.build_payload("m", list(MSGS), Params(max_tokens=300)),
            OpenAIProvider().build_chat_payload("m", list(MSGS), Params(max_tokens=300)),
            MistralProvider.build_payload("m", list(MSGS), Params(max_tokens=300)),
        ]
        for p in payloads:
            assert "system" not in p and "temperature" not in p
            assert p["messages"] == [{"role": "user", "content": "Coffee or tea? Pick one."}]

    def test_openai_uses_max_completion_tokens(self) -> None:
        """OpenAI reasoning models reject max_tokens, so the cap goes in max_completion_tokens."""
        p = OpenAIProvider().build_chat_payload("m", list(MSGS), Params(max_tokens=150))
        assert p["max_completion_tokens"] == 150 and "max_tokens" not in p

    def test_registry_params_pass_through(self) -> None:
        """Registry params (e.g. reasoning effort) reach the request; adapter keys don't."""
        params = Params(extra={"reasoning_effort": "minimal", "api": "chat"})
        p = OpenAIProvider().build_chat_payload("m", list(MSGS), params)
        assert p["reasoning_effort"] == "minimal" and "api" not in p

    def test_gemini_cap_goes_in_config(self) -> None:
        """Gemini takes the output cap and thinking settings in the generation config."""
        params = Params(max_tokens=300, extra={"thinking_config": {"thinking_budget": 0}})
        p = GoogleProvider.build_payload("gemini-x", list(MSGS), params)
        assert p["config"] == {"max_output_tokens": 300, "thinking_config": {"thinking_budget": 0}}


class TestParsing:
    def test_anthropic_keeps_only_text_blocks(self) -> None:
        """Thinking blocks are kept in raw but excluded from the answer text."""
        r = AnthropicProvider.parse(fixture("anthropic_message.json"), {})
        assert r.text == "I'm genuinely unsure."
        assert (r.finish_reason, r.usage.input_tokens, r.usage.output_tokens) == ("end_turn", 21, 9)

    def test_openai_chat_reports_reasoning_tokens(self) -> None:
        """Reasoning tokens are captured so truncation by hidden reasoning is visible."""
        r = OpenAICompatProvider.parse_chat(fixture("openai_chat.json"), {})
        assert (r.text, r.finish_reason, r.usage.reasoning_tokens) == ("Tea.", "stop", 38)

    def test_openai_responses_surfaces_truncation(self) -> None:
        """An incomplete Responses call reports why it stopped as finish_reason."""
        r = OpenAICompatProvider.parse_responses(fixture("openai_responses.json"), {})
        assert (r.text, r.finish_reason, r.usage.reasoning_tokens) == (
            "Cats",
            "max_output_tokens",
            149,
        )

    def test_gemini_drops_thought_parts(self) -> None:
        """Gemini thought summaries are not part of the answer."""
        r = GoogleProvider.parse(fixture("gemini_generate.json"), {})
        assert (r.text, r.finish_reason, r.usage.reasoning_tokens) == ("172", "STOP", 120)

    def test_mistral_chunked_content(self) -> None:
        """Mistral reasoning models return typed chunks; only text chunks are the answer."""
        r = MistralProvider.parse(fixture("mistral_chat.json"), {})
        assert r.text == "Un hibou."

    def test_empty_response_is_empty_text(self) -> None:
        """A response with no choices yields empty text rather than a crash."""
        assert OpenAICompatProvider.parse_chat({}, {}).text == ""


class _HTTPError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class FakeProvider(Provider):
    """Fails with the given exceptions first, then succeeds. Counts calls and concurrency."""

    name = "fake"
    env_var = "FAKE_PROVIDER_KEY"

    def __init__(self, failures: list[BaseException], limits: Limits, delay: float = 0) -> None:
        super().__init__(limits=limits, api_key="test-key")
        self.failures = list(failures)
        self.calls = 0
        self.delay = delay
        self.active = 0
        self.peak = 0

    async def _complete(self, model_id: str, messages: list[Message], params: Params) -> Response:
        self.calls += 1
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(self.delay)
            if self.failures:
                raise self.failures.pop(0)
            return Response("ok", {}, Usage(), 0.0, "stop", {"model": model_id})
        finally:
            self.active -= 1

    async def _list_models(self) -> list[ListedModel]:
        return [ListedModel("fake-1")]


FAST = Limits(
    concurrency=2,
    requests_per_minute=0,
    timeout_s=1,
    max_attempts=3,
    initial_wait_s=0.001,
    max_wait_s=0.002,
)


class TestRetries:
    @pytest.mark.parametrize("status", [429, 500, 503, 529])
    def test_retryable_statuses(self, status: int) -> None:
        """Rate limits and server errors are retried."""
        assert is_retryable(_HTTPError(status))

    @pytest.mark.parametrize("status", [400, 401, 403, 404])
    def test_client_errors_are_not_retried(self, status: int) -> None:
        """Bad requests, auth errors and unknown models fail immediately."""
        assert not is_retryable(_HTTPError(status))

    def test_recovers_after_transient_errors(self) -> None:
        """Two 429s then success: one result, three calls."""
        p = FakeProvider([_HTTPError(429), _HTTPError(503)], FAST)
        r = asyncio.run(p.complete("m", list(MSGS), Params()))
        assert (r.text, p.calls) == ("ok", 3)

    def test_gives_up_after_max_attempts(self) -> None:
        """Persistent failures surface after max_attempts calls."""
        p = FakeProvider([_HTTPError(500)] * 5, FAST)
        with pytest.raises(_HTTPError):
            asyncio.run(p.complete("m", list(MSGS), Params()))
        assert p.calls == 3

    def test_client_error_is_raised_at_once(self) -> None:
        """A 404 (unknown model) is not retried."""
        p = FakeProvider([_HTTPError(404)], FAST)
        with pytest.raises(_HTTPError):
            asyncio.run(p.complete("m", list(MSGS), Params()))
        assert p.calls == 1

    def test_timeout_is_retried(self) -> None:
        """A call slower than timeout_s counts as a retryable failure."""
        limits = Limits(
            concurrency=1,
            requests_per_minute=0,
            timeout_s=0.01,
            max_attempts=2,
            initial_wait_s=0.001,
            max_wait_s=0.002,
        )
        p = FakeProvider([], limits, delay=0.05)
        with pytest.raises(TimeoutError):
            asyncio.run(p.complete("m", list(MSGS), Params()))
        assert p.calls == 2

    def test_normalised_error_flag(self) -> None:
        """ProviderError carries its own retryable flag."""
        assert is_retryable(ProviderError("x", "boom", 418, retryable=True))


class TestLimits:
    def test_concurrency_cap(self) -> None:
        """No more than `concurrency` calls run at once."""
        p = FakeProvider([], FAST, delay=0.02)

        async def run() -> None:
            await asyncio.gather(*(p.complete("m", list(MSGS), Params()) for _ in range(6)))

        asyncio.run(run())
        assert p.peak == 2

    def test_latency_is_recorded(self) -> None:
        """complete() fills in the measured latency."""
        p = FakeProvider([], FAST, delay=0.01)
        r = asyncio.run(p.complete("m", list(MSGS), Params()))
        assert r.latency_s >= 0.01

    def test_missing_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A provider without its env var raises MissingKeyError and never calls the API."""
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        p = AnthropicProvider()
        assert not p.has_key()
        with pytest.raises(MissingKeyError):
            _ = p.api_key
