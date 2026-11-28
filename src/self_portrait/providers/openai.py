"""OpenAI (ChatGPT family)."""

from __future__ import annotations

from self_portrait.providers.openai_compat import OpenAICompatProvider


class OpenAIProvider(OpenAICompatProvider):
    name = "openai"
    env_var = "OPENAI_API_KEY"
    base_url = None  # SDK default
    # max_tokens is deprecated on Chat Completions and rejected by reasoning models.
    max_tokens_field = "max_completion_tokens"
