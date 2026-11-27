"""The Claude adapter (TST ADR-0005): one Messages API call per event, text or conversation
turn, with JSON constrained by a schema. From TST `tst/llm/anthropic_adapter.py` at
`3da2f5b`; changed: which text kinds use the story model is a constructor argument (TST's
`coo`, `explain`, `letter`), and a conversation's schema comes with its prompt.

Never used in tests (they use MockLLMAdapter); a missing key or any API error is a failed
completion, which the game's service answers with the template.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import anthropic

from simcore_llm.base import (
    EVENT_SCHEMA,
    SUGGEST_SCHEMA,
    Completion,
    ConversationPrompt,
    EventPrompt,
    TextPrompt,
    Usage,
)

log = logging.getLogger(__name__)

EVENT_MAX_TOKENS = 4000  # room for thinking plus a short event
TEXT_MAX_TOKENS = 1500  # a few lines of text
TIMEOUT_SECONDS = 60.0  # one call; the player is waiting on Continue
EFFORT = "low"  # flavour text, not reasoning (TST ADR-0005 section 7)


class AnthropicAdapter:
    name = "claude"

    def __init__(
        self,
        api_key: str,
        model_events: str,
        model_story: str,
        *,
        story_text_kinds: frozenset[str] = frozenset(),
    ) -> None:
        self.client = anthropic.Anthropic(api_key=api_key, timeout=TIMEOUT_SECONDS, max_retries=1)
        self.model_events = model_events
        self.model_story = model_story
        self.story_text_kinds = story_text_kinds

    def _call(
        self,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        schema: dict[str, Any] | None,
    ) -> Completion:
        started = time.monotonic()
        params: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {"effort": EFFORT},
        }
        if schema is not None:
            params["output_config"]["format"] = {"type": "json_schema", "schema": schema}
        try:
            response = self.client.messages.create(**params)
        except anthropic.APIConnectionError as exc:
            return Completion(None, error=f"connection: {exc}")
        except anthropic.RateLimitError as exc:
            return Completion(None, error=f"rate limited: {exc.message}")
        except anthropic.APIStatusError as exc:
            return Completion(None, error=f"api {exc.status_code}: {exc.message}")
        latency = int((time.monotonic() - started) * 1000)
        usage = Usage(response.model, response.usage.input_tokens, response.usage.output_tokens)
        if response.stop_reason in ("refusal", "max_tokens"):
            return Completion(None, usage, latency, f"stopped: {response.stop_reason}")
        text = next((b.text for b in response.content if b.type == "text"), "")
        if schema is None:
            return Completion(text.strip(), usage, latency)
        try:
            return Completion(json.loads(text), usage, latency)
        except ValueError as exc:
            return Completion(None, usage, latency, f"invalid JSON: {exc}")

    def generate_event(self, prompt: EventPrompt) -> Completion:
        model = self.model_story if prompt.kind == "story" else self.model_events
        user = prompt.user if prompt.retry_note is None else f"{prompt.user}\n\n{prompt.retry_note}"
        return self._call(model, prompt.system, user, EVENT_MAX_TOKENS, EVENT_SCHEMA)

    def generate_text(self, prompt: TextPrompt) -> Completion:
        story = prompt.kind in self.story_text_kinds
        model = self.model_story if story else self.model_events
        return self._call(model, prompt.system, prompt.user, TEXT_MAX_TOKENS, None)

    def generate_conversation(self, prompt: ConversationPrompt) -> Completion:
        """The small model scores and suggests (JSON); replies are text (TST ADR-0023)."""
        if prompt.kind == "reply":
            return self._call(self.model_events, prompt.system, prompt.user, TEXT_MAX_TOKENS, None)
        schema = prompt.schema if prompt.kind == "classify" else SUGGEST_SCHEMA
        if schema is None:
            return Completion(None, error="classify prompt without a schema")
        return self._call(self.model_events, prompt.system, prompt.user, TEXT_MAX_TOKENS, schema)
