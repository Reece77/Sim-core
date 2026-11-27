"""The two adapters that never call a network (TST ADR-0005 section 1), from TST
`tst/llm/offline.py` at `3da2f5b`; changed: TST's COO answer is a game-supplied text hook.

`TemplateAdapter` is offline play: it returns the template's own draft and text.
`MockLLMAdapter` is used by every test: deterministic, it returns the template draft with a
marked title, or scripted drafts in order, and reports token counts for the budget meter.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from simcore_llm.base import Completion, ConversationPrompt, EventPrompt, TextPrompt, Usage

MOCK_MODEL = "mock"
CHARS_PER_TOKEN = 4  # rough token estimate for the mock's usage


class TemplateAdapter:
    name = "template"

    def generate_event(self, prompt: EventPrompt) -> Completion:
        return Completion(copy.deepcopy(prompt.fallback))

    def generate_text(self, prompt: TextPrompt) -> Completion:
        return Completion(prompt.fallback)

    def generate_conversation(self, prompt: ConversationPrompt) -> Completion:
        return Completion(copy.deepcopy(prompt.fallback))


class MockLLMAdapter:
    """Deterministic stand-in for Claude. `script` drafts (or a function of the prompt) are
    returned in order; after them, or without them, the template draft with "[mock]" ahead of
    its title. `text` maps a text kind to a function of the prompt's user text (TST's COO)."""

    name = "mock"

    def __init__(
        self,
        script: Sequence[dict[str, Any] | None]
        | Callable[[EventPrompt], dict[str, Any] | None] = (),
        model: str = MOCK_MODEL,
        conversation: Callable[[ConversationPrompt], dict[str, Any] | str | None] | None = None,
        text: Mapping[str, Callable[[str], str]] | None = None,
        marked_text_kinds: frozenset[str] = frozenset({"explain"}),
    ) -> None:
        self.script = script
        self.model = model
        self.conversation = conversation
        self.text = dict(text or {})
        self.marked_text_kinds = marked_text_kinds
        self.calls: list[EventPrompt | TextPrompt | ConversationPrompt] = []

    def _usage(self, system: str, user: str, out: str) -> Usage:
        return Usage(
            self.model,
            (len(system) + len(user)) // CHARS_PER_TOKEN,
            max(1, len(out) // CHARS_PER_TOKEN),
        )

    def generate_event(self, prompt: EventPrompt) -> Completion:
        index = sum(1 for c in self.calls if isinstance(c, EventPrompt))
        self.calls.append(prompt)
        draft: dict[str, Any] | None
        if callable(self.script):
            draft = self.script(prompt)
        elif index < len(self.script):
            draft = self.script[index]
        else:
            draft = copy.deepcopy(prompt.fallback)
            draft["title"] = f"[mock] {draft['title']}"
        return Completion(draft, self._usage(prompt.system, prompt.user, str(draft)))

    def generate_text(self, prompt: TextPrompt) -> Completion:
        self.calls.append(prompt)
        hook = self.text.get(prompt.kind)
        if hook is not None:
            text = hook(prompt.user)
        elif prompt.kind in self.marked_text_kinds:
            text = f"[mock] {prompt.fallback}"
        else:
            text = prompt.fallback
        return Completion(text, self._usage(prompt.system, prompt.user, text))

    def generate_conversation(self, prompt: ConversationPrompt) -> Completion:
        self.calls.append(prompt)
        out: dict[str, Any] | str | None
        if self.conversation is not None:
            out = self.conversation(prompt)
        elif prompt.kind == "reply" and isinstance(prompt.fallback, str):
            out = f"[mock] {prompt.fallback}"
        else:
            out = copy.deepcopy(prompt.fallback)
        if out is None:
            return Completion(None, self._usage(prompt.system, prompt.user, ""), error="scripted")
        return Completion(out, self._usage(prompt.system, prompt.user, str(out)))
