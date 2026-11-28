"""Google Gemini API via google-genai (not Vertex AI)."""

from __future__ import annotations

from typing import Any

from google import genai
from google.genai import types

from self_portrait.providers.base import (
    ListedModel,
    Message,
    Params,
    Provider,
    Response,
    Usage,
    to_dict,
)


class GoogleProvider(Provider):
    name = "google"
    env_var = "GEMINI_API_KEY"

    def _client(self) -> genai.Client:
        return genai.Client(
            api_key=self.api_key,
            http_options=types.HttpOptions(timeout=int(self.limits.timeout_s * 1000)),
        )

    @staticmethod
    def build_payload(model_id: str, messages: list[Message], params: Params) -> dict[str, Any]:
        config: dict[str, Any] = {"max_output_tokens": params.max_tokens}
        config.update(params.extra)  # e.g. {"thinking_config": {"thinking_budget": 0}}
        return {
            "model": model_id,
            "contents": [{"role": m.role, "parts": [{"text": m.content}]} for m in messages],
            "config": config,
        }

    @staticmethod
    def parse(raw: dict[str, Any], payload: dict[str, Any]) -> Response:
        candidates = raw.get("candidates") or [{}]
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text") or "" for p in parts if not p.get("thought"))
        usage = raw.get("usage_metadata") or {}
        return Response(
            text=text,
            raw=raw,
            usage=Usage(
                input_tokens=usage.get("prompt_token_count"),
                output_tokens=usage.get("candidates_token_count"),
                reasoning_tokens=usage.get("thoughts_token_count"),
            ),
            latency_s=0.0,
            finish_reason=candidates[0].get("finish_reason"),
            request=payload,
        )

    async def _complete(self, model_id: str, messages: list[Message], params: Params) -> Response:
        payload = self.build_payload(model_id, messages, params)
        client = self._client()
        resp = await client.aio.models.generate_content(
            model=payload["model"],
            contents=payload["contents"],
            config=types.GenerateContentConfig(**payload["config"]),
        )
        return self.parse(to_dict(resp), payload)

    async def _list_models(self) -> list[ListedModel]:
        client = self._client()
        out: list[ListedModel] = []
        async for m in await client.aio.models.list(config={"page_size": 1000}):
            raw = to_dict(m)
            out.append(ListedModel(id=raw["name"].removeprefix("models/"), raw=raw))
        return out
