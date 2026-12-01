"""What a game's events are made of (SC-0014): its template vocabulary (`EventCatalog`) and
the words of its effect targets (`TargetScheme`).

PT kept these as module constants beside its template schema (`ptk/sim/events/data.py`);
here they are one frozen value the game builds from its own data, and every check the
template schema, the director, the effects and the draft validator make reads it.

Two names are the core's own, because the core runs them: the `follow_up` effect (a critical
event's next-month follow-up, queued by the core) and the `modifier` effect (a lasting percent
change to one stat, run by `simcore.events.modifiers`). The trigger names `storyline` and
`follow_up` are the core's scheduled triggers. Every other effect, trigger, category and
placeholder is the game's.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final

FOLLOW_UP: Final = "follow_up"  # effect and trigger: a critical event's follow-up (TST 16.3)
MODIFIER: Final = "modifier"  # effect: a lasting percent change to one stat (TST 23.2)
STORYLINE: Final = "storyline"  # trigger: a scheduled storyline step (TST 16.6)
PAIR_WORD: Final = "pair"  # template target word for two people (it also needs a person)


@dataclass(frozen=True, slots=True)
class EffectKind:
    """One effect type a template or a draft may carry.

    - `targets`: the template target words it may use ("" for none, as a follow-up).
    - `valueless`: it happens or not, with no size (no share in a template).
    - `non_negative`: never negative (a raise, a skill boost).
    - `money`: a sum in minor units, capped in basis points of the event's cash base and
      rounded to whole units (`simcore.events.formulas.money_cap`).
    - `not_minor`: only on major and critical templates; `critical_only`: only on critical.
    - `template_only`: a draft may carry it only where the template's own choices do.
    """

    name: str
    targets: tuple[str, ...]
    valueless: bool = False
    non_negative: bool = False
    money: bool = False
    not_minor: bool = False
    critical_only: bool = False
    template_only: bool = False


@dataclass(frozen=True, slots=True)
class EventCatalog:
    """A game's event vocabulary.

    - `categories`: template categories.
    - `triggers`: triggers the game computes from state each month, in table order.
    - `draws`: triggers the game draws per subject on the director's stream before the picks
      (PT's per-project draws); drawn like `triggers`.
    - `crises`: crisis triggers, checked apart from the drawn ones; each brings its critical
      template whenever it holds and the critical gap allows (TST 23.3).
    - `engine_queued`: triggers the game's engine queues by template id, never drawn.
    - `quiet`: the trigger whose templates fill a month whose candidates are all cooling down.
    - `effects`: the effect types, in catalog order.
    - `modifier_stats`: what a modifier may change, with the target words each accepts;
      `stat_labels` their words for the player.
    - `placeholders`: the names a template may write in braces.
    - `supplies`: what each trigger can name (placeholders and target words); `always` what
      any trigger can name.
    - `money_scale`: minor units per major unit (drafts write money in major units).
    """

    categories: tuple[str, ...]
    triggers: tuple[str, ...]
    effects: tuple[EffectKind, ...]
    placeholders: tuple[str, ...]
    draws: tuple[str, ...] = ()
    crises: tuple[str, ...] = ()
    engine_queued: tuple[str, ...] = ()
    quiet: str | None = None
    modifier_stats: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    stat_labels: Mapping[str, str] = field(default_factory=dict)
    supplies: Mapping[str, frozenset[str]] = field(default_factory=dict)
    always: frozenset[str] = frozenset()
    money_scale: int = 100  # tunable-exempt: minor units per major unit

    @property
    def scheduled(self) -> tuple[str, ...]:
        return (STORYLINE, FOLLOW_UP, *self.engine_queued)

    @property
    def critical_triggers(self) -> tuple[str, ...]:
        return (*self.crises, *self.engine_queued, STORYLINE)

    @property
    def drawn(self) -> tuple[str, ...]:
        """Triggers the director picks candidates for: the computed ones and the draws."""
        return (*self.triggers, *self.draws)

    @property
    def all_triggers(self) -> tuple[str, ...]:
        return (*self.triggers, *self.draws, *self.crises, *self.scheduled)

    @property
    def effect_names(self) -> tuple[str, ...]:
        return tuple(e.name for e in self.effects)

    def effect(self, name: str) -> EffectKind | None:
        return next((e for e in self.effects if e.name == name), None)

    def names_where(self, flag: str) -> tuple[str, ...]:
        """The effect names with `flag` set (valueless, non_negative, money, ...)."""
        return tuple(e.name for e in self.effects if getattr(e, flag))

    def is_money(self, name: str) -> bool:
        kind = self.effect(name)
        return kind is not None and kind.money

    def is_valueless(self, name: str) -> bool:
        kind = self.effect(name)
        return kind is not None and kind.valueless

    def is_non_negative(self, name: str) -> bool:
        kind = self.effect(name)
        return kind is not None and kind.non_negative


@dataclass(frozen=True, slots=True)
class TargetScheme:
    """The words of a game's effect targets. A target string is `<kind>:<id>` (a pair is
    `<pair>:<a>-<b>`, a < b), an id-less word, or "" (a follow-up). The kinds are:

    - `person`, `pair`, `unit`: the event's people and org unit (the same words in every game
      so far, and the defaults);
    - `entity`: the entity itself (PT names it by its own word);
    - `party`, `project`: the event's party and project slots, when the game has them;
    - `extras`: id-less words for something entity-wide (PT has one, for its governing body).

    Template target words are the same words plus `other` (the event's second person, whose
    target kind is `person`). The eligible list of an event is, in order: each person, the
    pair, the unit, the entity, the party, the project, then the extras.
    """

    entity: str
    party: str | None = None
    project: str | None = None
    extras: tuple[str, ...] = ()
    person: str = "person"
    pair: str = PAIR_WORD
    unit: str = "unit"
    other: str = "other"

    def kind_of_word(self, word: str) -> str:
        """The target kind a template word names ("other" is a person)."""
        return self.person if word == self.other else word

    def kinds_of_words(self, words: tuple[str, ...]) -> frozenset[str]:
        return frozenset(self.kind_of_word(w) for w in words)


def parse_target(target: str) -> tuple[str, tuple[int, ...]]:
    """Split a target: "person:12" is ("person", (12,)), "pair:3-9" is ("pair", (3, 9)), an
    id-less word is (word, ())."""
    kind, _, rest = target.partition(":")
    if not rest:
        return kind, ()
    try:
        return kind, tuple(int(x) for x in rest.split("-"))
    except ValueError:
        return kind, ()


def kind_id(target: str) -> tuple[str, int | None]:
    """A modifier's target as (kind, id); the id is None unless it is a plain number."""
    kind, _, rest = target.partition(":")
    return kind, int(rest) if rest.isdigit() else None
