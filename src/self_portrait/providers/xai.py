"""xAI (Grok family), OpenAI-compatible endpoint."""

from __future__ import annotations

from self_portrait.providers.openai_compat import OpenAICompatProvider


class XAIProvider(OpenAICompatProvider):
    name = "xai"
    env_var = "XAI_API_KEY"
    base_url = "https://api.x.ai/v1"
    max_tokens_field = "max_tokens"
