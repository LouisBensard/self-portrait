"""DeepSeek native API, OpenAI-compatible endpoint."""

from __future__ import annotations

from self_portrait.providers.openai_compat import OpenAICompatProvider


class DeepSeekProvider(OpenAICompatProvider):
    name = "deepseek"
    env_var = "DEEPSEEK_API_KEY"
    base_url = "https://api.deepseek.com"
    max_tokens_field = "max_tokens"
