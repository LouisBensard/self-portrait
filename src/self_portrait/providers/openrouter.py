"""OpenRouter: fallback route for retired and open-weight releases."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx

from self_portrait.providers.base import ListedModel
from self_portrait.providers.openai_compat import OpenAICompatProvider

MODELS_URL = "https://openrouter.ai/api/v1/models"


class OpenRouterProvider(OpenAICompatProvider):
    name = "openrouter"
    env_var = "OPENROUTER_API_KEY"
    base_url = "https://openrouter.ai/api/v1"
    max_tokens_field = "max_tokens"
    extra_headers = {"X-Title": "Self-Portrait research"}

    async def _list_models(self) -> list[ListedModel]:
        # The model list is public: no key needed, so discover works before keys exist.
        async with httpx.AsyncClient(timeout=self.limits.timeout_s) as client:
            resp = await client.get(MODELS_URL)
            resp.raise_for_status()
        return [
            ListedModel(
                id=m["id"],
                created=datetime.fromtimestamp(m["created"], UTC) if m.get("created") else None,
                raw=m,
            )
            for m in resp.json()["data"]
        ]
