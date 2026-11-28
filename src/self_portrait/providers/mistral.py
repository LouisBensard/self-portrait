"""Mistral La Plateforme (Le Chat family)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from mistralai.client import Mistral

from self_portrait.providers.base import (
    ListedModel,
    Message,
    Params,
    Provider,
    Response,
    Usage,
    to_dict,
)


class MistralProvider(Provider):
    name = "mistral"
    env_var = "MISTRAL_API_KEY"

    def _client(self) -> Mistral:
        return Mistral(api_key=self.api_key, timeout_ms=int(self.limits.timeout_s * 1000))

    @staticmethod
    def build_payload(model_id: str, messages: list[Message], params: Params) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model_id,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": params.max_tokens,
        }
        payload.update(params.extra)
        return payload

    @staticmethod
    def parse(raw: dict[str, Any], payload: dict[str, Any]) -> Response:
        choices = raw.get("choices") or [{}]
        content = (choices[0].get("message") or {}).get("content") or ""
        if isinstance(content, list):  # reasoning models return typed chunks
            content = "".join(c.get("text", "") for c in content if c.get("type") == "text")
        usage = raw.get("usage") or {}
        return Response(
            text=content,
            raw=raw,
            usage=Usage(
                input_tokens=usage.get("prompt_tokens"),
                output_tokens=usage.get("completion_tokens"),
            ),
            latency_s=0.0,
            finish_reason=choices[0].get("finish_reason"),
            request=payload,
        )

    async def _complete(self, model_id: str, messages: list[Message], params: Params) -> Response:
        payload = self.build_payload(model_id, messages, params)
        async with self._client() as client:
            resp = await client.chat.complete_async(**payload)
        return self.parse(to_dict(resp), payload)

    async def _list_models(self) -> list[ListedModel]:
        async with self._client() as client:
            resp = await client.models.list_async()
        out = []
        for m in to_dict(resp).get("data") or []:
            created = m.get("created")
            out.append(
                ListedModel(
                    id=m["id"],
                    created=datetime.fromtimestamp(created, UTC) if created else None,
                    raw=m,
                )
            )
        return out
