"""Anthropic Messages API (Claude family)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from anthropic import AsyncAnthropic

from self_portrait.providers.base import (
    ListedModel,
    Message,
    Params,
    Provider,
    Response,
    Usage,
    to_dict,
)


class AnthropicProvider(Provider):
    name = "anthropic"
    env_var = "ANTHROPIC_API_KEY"

    def _client(self) -> AsyncAnthropic:
        return AsyncAnthropic(api_key=self.api_key, max_retries=0, timeout=self.limits.timeout_s)

    @staticmethod
    def build_payload(model_id: str, messages: list[Message], params: Params) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model_id,
            "max_tokens": params.max_tokens,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        payload.update(params.extra)
        return payload

    @staticmethod
    def parse(raw: dict[str, Any], payload: dict[str, Any]) -> Response:
        text = "".join(
            b.get("text", "") for b in raw.get("content") or [] if b.get("type") == "text"
        )
        usage = raw.get("usage") or {}
        return Response(
            text=text,
            raw=raw,
            usage=Usage(
                input_tokens=usage.get("input_tokens"),
                output_tokens=usage.get("output_tokens"),
            ),
            latency_s=0.0,
            finish_reason=raw.get("stop_reason"),
            request=payload,
        )

    async def _complete(self, model_id: str, messages: list[Message], params: Params) -> Response:
        payload = self.build_payload(model_id, messages, params)
        async with self._client() as client:
            resp = await client.messages.create(**payload)
        return self.parse(to_dict(resp), payload)

    async def _list_models(self) -> list[ListedModel]:
        out: list[ListedModel] = []
        async with self._client() as client:
            async for m in client.models.list(limit=100):
                raw = to_dict(m)
                created = raw.get("created_at")
                out.append(
                    ListedModel(
                        id=raw["id"],
                        created=datetime.fromisoformat(created)
                        if isinstance(created, str)
                        else created,
                        raw=raw,
                    )
                )
        return out
