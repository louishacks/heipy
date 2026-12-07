"""Deterministic model adapter for tests and offline development."""

from __future__ import annotations

from collections.abc import Callable

from peritus.errors import ModelError
from peritus.models.base import ModelAdapter, ModelRequest, ModelResponse, Pricing
from peritus.trace import Usage

Reply = str | Exception


class MockAdapter(ModelAdapter):
    """Returns scripted replies in order (or from a function) and records every request.

    Token counts are whitespace word counts, so cost estimates are reproducible.
    """

    def __init__(
        self,
        replies: list[Reply] | Callable[[ModelRequest], Reply] | None = None,
        *,
        model_id: str = "mock",
        pricing: Pricing | None = None,
    ) -> None:
        self.model_id = model_id
        self.pricing = pricing
        self._replies = replies
        self._index = 0
        self.requests: list[ModelRequest] = []

    def _next(self, request: ModelRequest) -> Reply:
        if self._replies is None:
            return "Mock answer."
        if callable(self._replies):
            return self._replies(request)
        if self._index >= len(self._replies):
            raise ModelError("MockAdapter ran out of scripted replies")
        reply = self._replies[self._index]
        self._index += 1
        return reply

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        reply = self._next(request)
        if isinstance(reply, Exception):
            raise reply
        usage = Usage(
            input_tokens=sum(len(m.content.split()) for m in request.messages),
            output_tokens=len(reply.split()),
        )
        return ModelResponse(
            text=reply,
            model=self.model_id,
            usage=self._with_cost(usage),
            latency_ms=0.0,
            finish_reason="stop",
        )
