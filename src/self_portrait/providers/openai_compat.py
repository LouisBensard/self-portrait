"""OpenAI-style adapter (Chat Completions or Responses). Base for xAI, DeepSeek and OpenRouter."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from openai import AsyncOpenAI

from self_portrait.providers.base import (
    ListedModel,
    Message,
    Params,
    Provider,
    Response,
    Usage,
    to_dict,
)

# Keys in registry params that steer the adapter and are not sent to the API.
ADAPTER_KEYS = {"api"}


class OpenAICompatProvider(Provider):
    base_url: str | None = None
    max_tokens_field: str = "max_tokens"
    extra_headers: dict[str, str] = {}

    def _client(self) -> AsyncOpenAI:
        # Retries are handled by Provider.complete, so the SDK's own retries are off.
        return AsyncOpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            max_retries=0,
            timeout=self.limits.timeout_s,
            default_headers=self.extra_headers or None,
        )

    def build_chat_payload(
        self, model_id: str, messages: list[Message], params: Params
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model_id,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            self.max_tokens_field: params.max_tokens,
        }
        payload.update({k: v for k, v in params.extra.items() if k not in ADAPTER_KEYS})
        return payload

    def build_responses_payload(
        self, model_id: str, messages: list[Message], params: Params
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model_id,
            "input": [{"role": m.role, "content": m.content} for m in messages],
            "max_output_tokens": params.max_tokens,
            "store": False,
        }
        payload.update({k: v for k, v in params.extra.items() if k not in ADAPTER_KEYS})
        return payload

    async def _complete(self, model_id: str, messages: list[Message], params: Params) -> Response:
        if params.extra.get("api") == "responses":
            return await self._complete_responses(model_id, messages, params)
        payload = self.build_chat_payload(model_id, messages, params)
        async with self._client() as client:
            resp = await client.chat.completions.create(**payload)
        raw = to_dict(resp)
        return self.parse_chat(raw, payload)

    @staticmethod
    def parse_chat(raw: dict[str, Any], payload: dict[str, Any]) -> Response:
        choices = raw.get("choices") or [{}]
        msg = choices[0].get("message") or {}
        usage = raw.get("usage") or {}
        details = usage.get("completion_tokens_details") or {}
        return Response(
            text=msg.get("content") or "",
            raw=raw,
            usage=Usage(
                input_tokens=usage.get("prompt_tokens"),
                output_tokens=usage.get("completion_tokens"),
                reasoning_tokens=details.get("reasoning_tokens"),
            ),
            latency_s=0.0,
            finish_reason=choices[0].get("finish_reason"),
            request=payload,
        )

    async def _complete_responses(
        self, model_id: str, messages: list[Message], params: Params
    ) -> Response:
        payload = self.build_responses_payload(model_id, messages, params)
        async with self._client() as client:
            resp = await client.responses.create(**payload)
        raw = to_dict(resp)
        return self.parse_responses(raw, payload)

    @staticmethod
    def parse_responses(raw: dict[str, Any], payload: dict[str, Any]) -> Response:
        texts = [
            part.get("text", "")
            for item in raw.get("output") or []
            if item.get("type") == "message"
            for part in item.get("content") or []
            if part.get("type") == "output_text"
        ]
        usage = raw.get("usage") or {}
        details = usage.get("output_tokens_details") or {}
        incomplete = (raw.get("incomplete_details") or {}).get("reason")
        return Response(
            text="".join(texts),
            raw=raw,
            usage=Usage(
                input_tokens=usage.get("input_tokens"),
                output_tokens=usage.get("output_tokens"),
                reasoning_tokens=details.get("reasoning_tokens"),
            ),
            latency_s=0.0,
            finish_reason=incomplete or raw.get("status"),
            request=payload,
        )

    async def _list_models(self) -> list[ListedModel]:
        out: list[ListedModel] = []
        async with self._client() as client:
            async for m in client.models.list():
                raw = to_dict(m)
                created = raw.get("created")
                out.append(
                    ListedModel(
                        id=raw["id"],
                        created=datetime.fromtimestamp(created, UTC) if created else None,
                        raw=raw,
                    )
                )
        return out
