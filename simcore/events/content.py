"""Content rules (SC-0014): checks a game registers, which the events machinery applies at
three points, so no event says or does what the game rules out.

- *Subject rules* `(state, template, person_ids) -> bool`: may this template be about these
  people? The director drops a candidate (and a crisis template) any rule refuses. PT: a
  `restricted` template is never about a person flagged real (ADR PT-0013).
- *Effect rules* `(state, effect_type, target) -> reason | None`: may this effect land on this
  target? Applying a choice skips a refused effect; a template's draft leaves it out; an LLM
  draft that gives one to an eligible target is rejected. PT: `resign` and `reveal_tag` never
  touch a person flagged real.
- *Text rules* `(state, texts) -> reason | None`: may a draft say this? A draft whose title,
  body, choice labels or storyline summary any rule refuses is rejected (the game's service
  retries, then falls back to the template). The third game: its content rules.

Rules are registered once, at start-up, in order; `bind` gives the machinery the rules for
one state. The core knows nothing of what a rule checks.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from simcore.events.templates import EventTemplate

type SubjectRule[S] = Callable[[S, EventTemplate, tuple[int, ...]], bool]
type EffectRule[S] = Callable[[S, str, str], str | None]
type TextRule[S] = Callable[[S, tuple[str, ...]], str | None]


@dataclass(frozen=True, slots=True)
class BoundContent:
    """The rules for one state: what the director, the effects and the draft checks call."""

    allows_subject: Callable[[EventTemplate, tuple[int, ...]], bool]
    refuse_effect: Callable[[str, str], str | None]
    refuse_texts: Callable[[tuple[str, ...]], str | None]


def _allow(_template: EventTemplate, _people: tuple[int, ...]) -> bool:
    return True


def _none(*_args: object) -> None:
    return None


ALLOW_ALL = BoundContent(_allow, _none, _none)  # no rules


class ContentRules[S]:
    """A game's content rules, in registration order."""

    def __init__(self) -> None:
        self._subjects: list[SubjectRule[S]] = []
        self._effects: list[EffectRule[S]] = []
        self._texts: list[TextRule[S]] = []

    def subject_rule(self, rule: SubjectRule[S]) -> SubjectRule[S]:
        """Register a subject rule (usable as a decorator)."""
        self._subjects.append(rule)
        return rule

    def effect_rule(self, rule: EffectRule[S]) -> EffectRule[S]:
        """Register an effect rule (usable as a decorator)."""
        self._effects.append(rule)
        return rule

    def text_rule(self, rule: TextRule[S]) -> TextRule[S]:
        """Register a text rule (usable as a decorator)."""
        self._texts.append(rule)
        return rule

    def bind(self, state: S) -> BoundContent:
        subjects, effects, texts = tuple(self._subjects), tuple(self._effects), tuple(self._texts)

        def allows(template: EventTemplate, people: tuple[int, ...]) -> bool:
            return all(rule(state, template, people) for rule in subjects)

        def refuse_effect(effect_type: str, target: str) -> str | None:
            for rule in effects:
                reason = rule(state, effect_type, target)
                if reason is not None:
                    return reason
            return None

        def refuse_texts(words: tuple[str, ...]) -> str | None:
            for rule in texts:
                reason = rule(state, words)
                if reason is not None:
                    return reason
            return None

        return BoundContent(allows, refuse_effect, refuse_texts)
