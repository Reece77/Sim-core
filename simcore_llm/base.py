"""The LLM adapter interface (TST ADR-0005 section 1, ADR-0023).

From TST `tst/llm/base.py` at `3da2f5b`; changed: prompt kinds are plain strings each game
defines (TST's `TextKind` literal and its move names stay TST's), and a conversation's
JSON schema travels with its prompt (`classify_schema(moves)` builds TST's shape from a
game's own move names). An adapter turns a prompt into words; it never sees state and never
writes it. Prompts are built only from public facts (`simcore_llm.prompts`).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

# The JSON the LLM returns for an event (TST spec 12, formulas.md 16.5).
EVENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "body": {"type": "string"},
        "choices": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "enum": ["A", "B", "C"]},
                    "label": {"type": "string"},
                    "do_nothing": {"type": "boolean"},
                    "effects": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "type": {"type": "string"},
                                "target": {"type": "string"},
                                "value": {"type": "number"},
                                "stat": {"type": "string"},
                                "months": {"type": "integer"},
                            },
                            "required": ["type", "target", "value"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["key", "label", "effects"],
                "additionalProperties": False,
            },
        },
        "storyline_summary": {"type": "string"},
    },
    "required": ["title", "body", "choices", "storyline_summary"],
    "additionalProperties": False,
}

SUGGEST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"replies": {"type": "array", "items": {"type": "string"}}},
    "required": ["replies"],
    "additionalProperties": False,
}


def classify_schema(moves: Iterable[str]) -> dict[str, Any]:
    """TST's classify schema (ADR-0023) for a game's own closed set of moves."""
    names = sorted(set(moves) | {"neutral"})
    return {
        "type": "object",
        "properties": {
            "moves": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "move": {"type": "string", "enum": names},
                        "term": {"type": "integer"},
                        "other": {"type": "integer"},
                        "fact": {"type": "integer"},
                    },
                    "required": ["move"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["moves"],
        "additionalProperties": False,
    }


type ConversationKind = Literal["classify", "suggest", "reply"]


@dataclass(frozen=True, slots=True)
class ConversationPrompt:
    """One conversation call. `fallback` is the template's answer in the same shape."""

    kind: ConversationKind
    system: str
    user: str
    fallback: dict[str, Any] | str
    schema: dict[str, Any] | None = None  # classify: the game's classify_schema(...)


@dataclass(frozen=True, slots=True)
class Usage:
    model: str
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True, slots=True)
class Completion:
    """What an adapter returned: a parsed draft (dict) or text, or None with an error."""

    content: dict[str, Any] | str | None
    usage: Usage | None = None
    latency_ms: int = 0
    error: str | None = None


@dataclass(frozen=True, slots=True)
class EventPrompt:
    event_id: int
    kind: str  # the game's model kind: "events" (small model) or "story" (larger)
    system: str
    user: str
    fallback: dict[str, Any]
    retry_note: str | None = None


@dataclass(frozen=True, slots=True)
class TextPrompt:
    kind: str  # the game's text kind
    system: str
    user: str
    fallback: str


@dataclass
class CallRecord:
    """One adapter call, for a game's call log and the meter."""

    purpose: str
    model: str
    prompt_hash: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_cents: float = 0.0  # real-world spend, fractional cents (ADR-0005 6), not game money
    latency_ms: int = 0
    outcome: str = "ok"  # ok, rejected, error, template, budget
    prompt: str | None = None
    response: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class LLMAdapter(Protocol):
    name: str  # "claude", "template" or "mock"

    def generate_event(self, prompt: EventPrompt) -> Completion: ...

    def generate_text(self, prompt: TextPrompt) -> Completion: ...

    def generate_conversation(self, prompt: ConversationPrompt) -> Completion: ...
