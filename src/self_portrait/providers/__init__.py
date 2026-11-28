"""Provider adapters behind one interface. See base.Provider."""

from __future__ import annotations

from self_portrait.providers.anthropic import AnthropicProvider
from self_portrait.providers.base import Limits, Message, Params, Provider, Response
from self_portrait.providers.deepseek import DeepSeekProvider
from self_portrait.providers.google import GoogleProvider
from self_portrait.providers.mistral import MistralProvider
from self_portrait.providers.openai import OpenAIProvider
from self_portrait.providers.openrouter import OpenRouterProvider
from self_portrait.providers.xai import XAIProvider

PROVIDERS: dict[str, type[Provider]] = {
    p.name: p
    for p in (
        AnthropicProvider,
        OpenAIProvider,
        GoogleProvider,
        XAIProvider,
        MistralProvider,
        DeepSeekProvider,
        OpenRouterProvider,
    )
}
NATIVE_PROVIDER = {
    "claude": "anthropic",
    "chatgpt": "openai",
    "gemini": "google",
    "grok": "xai",
    "lechat": "mistral",
    "deepseek": "deepseek",
}

__all__ = ["PROVIDERS", "NATIVE_PROVIDER", "Limits", "Message", "Params", "Provider", "Response"]
