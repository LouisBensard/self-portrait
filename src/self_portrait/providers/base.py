"""Common provider interface: complete() and list_models(), with retries, limits and timing."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}


@dataclass(frozen=True)
class Message:
    role: str  # "user" only, in this project: no system prompt, single turn
    content: str


@dataclass
class Params:
    """Per-call settings. Temperature is never sent: we measure provider defaults."""

    max_tokens: int = 300
    extra: dict[str, Any] = field(default_factory=dict)  # provider-specific, from registry params


@dataclass
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None


@dataclass
class Response:
    text: str
    raw: dict[str, Any]
    usage: Usage
    latency_s: float
    finish_reason: str | None
    request: dict[str, Any]  # the exact payload sent (minus auth)


@dataclass(frozen=True)
class ListedModel:
    id: str
    created: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Limits:
    concurrency: int = 2
    requests_per_minute: int = 30
    timeout_s: float = 120
    max_attempts: int = 6
    initial_wait_s: float = 1
    max_wait_s: float = 60


class ProviderError(Exception):
    """Normalised API error. status is the HTTP status when known."""

    def __init__(
        self, provider: str, message: str, status: int | None = None, retryable: bool = False
    ) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.status = status
        self.retryable = retryable


class MissingKeyError(ProviderError):
    pass


class _RateLimiter:
    """Spaces request starts at least 60/rpm seconds apart."""

    def __init__(self, rpm: int) -> None:
        self.interval = 60.0 / rpm if rpm > 0 else 0.0
        self._next = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            delay = self._next - now
            if delay > 0:
                await asyncio.sleep(delay)
            self._next = max(now, self._next) + self.interval


def status_of(exc: BaseException) -> int | None:
    for attr in ("status_code", "code", "status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    value = getattr(response, "status_code", None)
    return value if isinstance(value, int) else None


def is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, ProviderError):
        return exc.retryable
    if isinstance(exc, asyncio.TimeoutError | TimeoutError | ConnectionError):
        return True
    status = status_of(exc)
    if status is not None:
        return status in RETRYABLE_STATUS
    name = type(exc).__name__.lower()
    return any(k in name for k in ("timeout", "connection", "ratelimit", "overloaded"))


class Provider(ABC):
    """One adapter per API. Subclasses implement _complete and _list_models."""

    name: str
    env_var: str

    def __init__(self, limits: Limits | None = None, api_key: str | None = None) -> None:
        self.limits = limits or Limits()
        self._api_key = api_key
        self._sem = asyncio.Semaphore(self.limits.concurrency)
        self._rate = _RateLimiter(self.limits.requests_per_minute)

    @property
    def api_key(self) -> str:
        key = self._api_key or os.environ.get(self.env_var)
        if not key:
            raise MissingKeyError(self.name, f"{self.env_var} is not set")
        return key

    def has_key(self) -> bool:
        return bool(self._api_key or os.environ.get(self.env_var))

    async def complete(self, model_id: str, messages: list[Message], params: Params) -> Response:
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self.limits.max_attempts),
            wait=wait_random_exponential(
                multiplier=self.limits.initial_wait_s, max=self.limits.max_wait_s
            ),
            retry=retry_if_exception(is_retryable),
            reraise=True,
        ):
            with attempt:
                n = attempt.retry_state.attempt_number
                if n > 1:
                    logger.info(f"{self.name}:{model_id} retry {n}/{self.limits.max_attempts}")
                async with self._sem:
                    await self._rate.wait()
                    start = time.monotonic()
                    resp = await asyncio.wait_for(
                        self._complete(model_id, messages, params), self.limits.timeout_s
                    )
                    resp.latency_s = time.monotonic() - start
                    return resp
        raise AssertionError("unreachable")  # pragma: no cover

    async def list_models(self) -> list[ListedModel]:
        return await asyncio.wait_for(self._list_models(), self.limits.timeout_s)

    @abstractmethod
    async def _complete(
        self, model_id: str, messages: list[Message], params: Params
    ) -> Response: ...

    @abstractmethod
    async def _list_models(self) -> list[ListedModel]: ...


def to_dict(obj: Any) -> dict[str, Any]:
    """Best-effort conversion of SDK response objects to plain dicts."""
    for method in ("model_dump", "to_dict", "dict"):
        fn = getattr(obj, method, None)
        if callable(fn):
            try:
                return fn(mode="json") if method == "model_dump" else fn()
            except TypeError:
                return fn()
    return dict(obj) if isinstance(obj, dict) else {"repr": repr(obj)}
