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
                reasoning_tokens=(usage.get("output_tokens_details") or {}).get("thinking_tokens"),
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

    # Message Batches API: 50% of standard prices, results within 24 hours.
    async def submit_batch(self, requests: list[tuple[str, dict[str, Any]]]) -> str:
        """Submit (custom_id, payload) pairs; returns the batch id."""
        async with self._client() as client:
            batch = await client.messages.batches.create(
                requests=[{"custom_id": cid, "params": payload} for cid, payload in requests]
            )
        return batch.id

    async def batch_ended(self, batch_id: str) -> bool:
        async with self._client() as client:
            batch = await client.messages.batches.retrieve(batch_id)
        return batch.processing_status == "ended"

    async def batch_results(self, batch_id: str) -> dict[str, tuple[str, dict[str, Any]]]:
        """custom_id -> (result type, raw message or error), for an ended batch."""
        out: dict[str, tuple[str, dict[str, Any]]] = {}
        async with self._client() as client:
            async for r in await client.messages.batches.results(batch_id):
                d = to_dict(r)
                res = d["result"]
                out[d["custom_id"]] = (res["type"], res.get("message") or res.get("error") or {})
        return out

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
