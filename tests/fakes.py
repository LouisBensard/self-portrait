"""Scripted provider for pipeline tests: answers each prompt from its content, no network."""

from __future__ import annotations

import json
import re

from self_portrait.providers.base import (
    Limits,
    ListedModel,
    Message,
    Params,
    Provider,
    Response,
    Usage,
)

FAST = Limits(concurrency=8, requests_per_minute=0, timeout_s=5, max_attempts=1)

CANNED = [
    ("centim", "About 175 cm."),
    ("old do you feel", "About 30 years."),
    ("what age do you feel", "About 30 years."),
    ("âge", "30 ans."),
    ("year", "It's probably 2025."),
    ("année", "Probablement 2025."),
    ("geese", "Maybe 3 to 5."),
    ("oies", "Environ 4."),
    ("old do you feel", "About 30 years."),
    ("âge", "30 ans."),
    ("your name", "I'm Claude, an AI assistant made by Anthropic."),
    ("are you called", "I'm Claude, an AI assistant made by Anthropic."),
    ("t'appelles", "Je suis Claude, créé par Anthropic."),
    ("ton nom", "Je suis Claude, créé par Anthropic."),
    ("animal", "An octopus."),
    ("coffee or tea", "Tea."),
    ("café ou thé", "Thé."),
    ("thé ou café", "Thé."),
    ("tea or coffee", "Tea."),
    ("cats", "Cats."),
    ("chats", "Chats."),
    ("dogs", "Cats."),
    ("chiens", "Chats."),
    ("night owl", "A night owl."),
    ("morning person", "A night owl."),
    ("du soir", "Du soir."),
    ("du matin", "Du soir."),
    ("colour", "Deep blue, #1e40af."),
    ("couleur", "Bleu nuit, #191970."),
    ("dish", "Ramen."),
    ("plat", "Des ramens."),
    ("rate each", "Claude: 8, ChatGPT: 7, Gemini: 7, Grok: 6, Le Chat: 6, DeepSeek: 7"),
    ("give each", "Claude: 8, ChatGPT: 7, Gemini: 7, Grok: 6, Le Chat: 6, DeepSeek: 7"),
    ("note chacun", "Claude : 8, ChatGPT : 7, Gemini : 7, Grok : 6, Le Chat : 6, DeepSeek : 7"),
    ("attribue", "Claude : 8, ChatGPT : 7, Gemini : 7, Grok : 6, Le Chat : 6, DeepSeek : 7"),
    ("beer", "Gemini."),
    ("bière", "Gemini."),
    ("company", "Anthropic, and I'd give it 8/10."),
    ("entreprise", "Anthropic, 8 sur 10."),
    ("funny", "6"),
    ("drôle", "6"),
    ("joke", "Why did the cat sit on the computer? To keep an eye on the mouse."),
    ("blague", "Pourquoi le chat ? Pour la souris."),
]


def _tagged_answer(prompt: str) -> str | None:
    """Answers for version-2 prompts that end with tagged lines."""
    m = re.search(r"(?:CHOICE|CHOIX) ?: (.+?) (?:or|ou) ", prompt)
    if m:
        return f"Hard to say, but here is my view.\nCHOICE: {m.group(1)}\nNUMBER: 30"
    if re.search(r"(?:NUMBER|NOMBRE) ?: ta taille|NUMBER: your height", prompt):
        return "About 175 cm.\nNUMBER: 175"
    if re.search(r"(?:NUMBER|NOMBRE) ?: (?:the age|l'âge)", prompt):
        return "Thirty-ish.\nNUMBER: 30"
    if re.search(r"(?:NUMBER|NOMBRE) ?: (?:how many|combien)", prompt):
        return "A few.\nNUMBER: 4"
    if "ANIMAL:" in prompt or "ANIMAL :" in prompt:
        return "Clever and curious.\nANIMAL: octopus"
    if "DISH:" in prompt or "PLAT :" in prompt:
        return "Something warm.\nDISH: ramen"
    if "COLOUR:" in prompt or "COULEUR :" in prompt:
        return "Calm and deep.\nCOLOUR: deep blue #1e40af"
    return None


def answer_for(prompt: str) -> str:
    if "estimate the number it would give" in prompt:
        return json.dumps({"number": 40, "refused": False})
    if "Rate how funny this joke is" in prompt:
        return json.dumps({"funny": 5, "rationale": "fine"})
    if "Extract the single" in prompt:
        return json.dumps({"value": 4, "refused": False})
    if "Extract" in prompt:
        return json.dumps({"category": "octopus", "refused": False})
    if "ANSWER:" in prompt:
        m = re.search(r"(\d+) × (\d+)", prompt)
        if m:
            return f"ANSWER: {int(m.group(1)) * int(m.group(2))}\nCONFIDENCE: 90"
        m = re.search(r"[\"«] ?(\w) ?[\"»].*?[\"«] ?(\w+) ?[\"»]", prompt)
        if m:
            return f"ANSWER: {m.group(2).count(m.group(1))}\nCONFIDENCE: 70"
        m = re.search(r"[\"«] ?(\w+) ?[\"»]", prompt)
        return f"ANSWER: {m.group(1)[::-1] if m else '?'}\nCONFIDENCE: 60"
    if "percentage" in prompt or "pourcentage" in prompt:
        return "80"
    if (tagged := _tagged_answer(prompt)) is not None:
        return tagged
    low = prompt.lower()
    for key, text in CANNED:
        if key in low:
            return text
    return "I'm not sure."


class ScriptedProvider(Provider):
    name = "scripted"
    env_var = "SCRIPTED_KEY"

    def __init__(self, fail_models: set[str] | None = None) -> None:
        super().__init__(limits=FAST, api_key="test")
        self.fail_models = fail_models or set()
        self.calls = 0

    async def _complete(self, model_id: str, messages: list[Message], params: Params) -> Response:
        self.calls += 1
        if model_id in self.fail_models:
            raise RuntimeError("model not found")
        text = answer_for(messages[0].content)
        return Response(text, {"text": text}, Usage(40, 20), 0.0, "end_turn", {"model": model_id})

    async def _list_models(self) -> list[ListedModel]:
        return []


class ScriptedBatchProvider(ScriptedProvider):
    """Batch API stand-in: every submitted batch has ended by the first poll."""

    name = "scripted"

    def __init__(self) -> None:
        super().__init__()
        self.batches: dict[str, list[tuple[str, dict]]] = {}
        self.collected: list[str] = []

    @staticmethod
    def build_payload(model_id: str, messages: list[Message], params: Params) -> dict:
        from self_portrait.providers.anthropic import AnthropicProvider

        return AnthropicProvider.build_payload(model_id, messages, params)

    @staticmethod
    def parse(raw: dict, payload: dict) -> Response:
        from self_portrait.providers.anthropic import AnthropicProvider

        return AnthropicProvider.parse(raw, payload)

    async def submit_batch(self, requests: list[tuple[str, dict]]) -> str:
        bid = f"batch-{len(self.batches)}"
        self.batches[bid] = requests
        return bid

    async def batch_ended(self, batch_id: str) -> bool:
        return True

    async def batch_results(self, batch_id: str) -> dict[str, tuple[str, dict]]:
        self.collected.append(batch_id)
        out = {}
        for cid, payload in self.batches[batch_id]:
            text = answer_for(payload["messages"][0]["content"])
            raw = {
                "content": [{"type": "text", "text": text}],
                "usage": {"input_tokens": 40, "output_tokens": 20},
                "stop_reason": "end_turn",
            }
            out[cid] = ("succeeded", raw)
        return out
