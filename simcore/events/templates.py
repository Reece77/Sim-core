"""The event template schema (TST formulas.md 16.3-16.6), validated at load against the game's
`EventCatalog`.

Lifted from PT `ptk/sim/events/data.py` (ported from TST's): the Pydantic models and the
cross-template checks are general; the vocabulary they check against is the catalog. A game
binds its catalog by subclassing `EventTemplate` with `catalog = MY_CATALOG` (its YAML loads
into the subclass); with no catalog only the structural checks run.

Templates are the offline mode and the LLM fallback, so the checks make sure every drawn
trigger has a minor template, every critical trigger a critical one, every placeholder can be
filled from the trigger's subject, and every effect is in the catalog within its caps.
"""

from __future__ import annotations

import re
from typing import ClassVar, Final

from pydantic import BaseModel, ConfigDict, Field, model_validator

from simcore.events.catalog import FOLLOW_UP, MODIFIER, PAIR_WORD, STORYLINE, EventCatalog
from simcore.events.models import SEVERITIES, Severity

PLACEHOLDER_RE: Final = re.compile(r"\{([a-z_]+)\}")
CHOICE_KEYS: Final = ("A", "B", "C")


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class EffectSpec(_Frozen):
    """One effect of a template choice. `share` is the fraction of the severity's cap
    (negative: a loss or a cost; a money gain is a share of the smaller gain cap)."""

    type: str
    target: str = ""
    share: float = Field(default=0.0, ge=-1.0, le=1.0)
    stat: str | None = None  # modifier only
    months: int | None = Field(default=None, ge=1)  # modifier only, held to the severity's


class ChoiceSpec(_Frozen):
    key: str = Field(pattern=r"^[ABC]$")
    label: str = Field(min_length=1, max_length=80)  # tunable-exempt: button text length
    effects: tuple[EffectSpec, ...] = Field(default=(), max_length=3)  # tunable-exempt: TST 16.3
    do_nothing: bool = False  # TST 23.2: the one kind of choice allowed no effect

    @model_validator(mode="after")
    def _check(self) -> ChoiceSpec:
        if not self.effects and not self.do_nothing:
            raise ValueError(f"choice {self.key}: give it an effect or mark it do_nothing")
        if self.effects and self.do_nothing:
            raise ValueError(f"choice {self.key}: a do_nothing choice has no effects")
        return self


class StorylineSpec(_Frozen):
    """A storyline step (TST 16.6). Step 1 opens it (and names it); later steps are scheduled."""

    key: str = Field(min_length=1)
    step: int = Field(ge=1)
    title: str | None = None  # step 1 only
    next_after_turns: int | None = Field(default=None, ge=1)
    next_template: str | None = None
    summary: str = Field(min_length=1)


def effect_problem(spec: EffectSpec, catalog: EventCatalog) -> str | None:
    """The first thing wrong with one template effect against the catalog, or None."""
    kind = catalog.effect(spec.type)
    if kind is None:
        return f"unknown effect {spec.type!r}"
    if spec.type == MODIFIER:
        stats = catalog.modifier_stats
        if spec.stat is None or spec.stat not in stats or spec.months is None:
            return f"a modifier needs a stat in {list(stats)} and months"
        if spec.target not in stats[spec.stat]:
            return f"a {spec.stat} modifier may target {list(stats[spec.stat])}"
    elif spec.stat is not None or spec.months is not None:
        return "only a modifier has a stat and months"
    if spec.target not in kind.targets:
        return f"{spec.type} may target {list(kind.targets)}, not {spec.target!r}"
    if kind.valueless and spec.share:
        return f"{spec.type} takes no share"
    if not kind.valueless and not spec.share:
        return f"{spec.type} needs a non-zero share"
    if kind.non_negative and spec.share < 0:
        return f"{spec.type} cannot be negative"
    return None


class EventTemplate(_Frozen):
    """One template. Subclass it with `catalog = <the game's EventCatalog>` to check its
    vocabulary at load; `restricted` marks a template the game's subject rules may refuse for
    some people (PT: never about a person flagged real, ADR PT-0013)."""

    catalog: ClassVar[EventCatalog | None] = None

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    category: str
    trigger: str
    severities: tuple[Severity, ...] = Field(min_length=1)
    weight: float = Field(gt=0)
    title: str = Field(min_length=1)
    body: str = Field(min_length=1)
    choices: tuple[ChoiceSpec, ...] = Field(min_length=2, max_length=3)  # tunable-exempt: 16.3
    storyline: StorylineSpec | None = None
    follow_up: str | None = None
    restricted: bool = False

    @property
    def is_critical(self) -> bool:
        return "critical" in self.severities

    def texts(self) -> tuple[str, ...]:
        story = (self.storyline.summary, self.storyline.title or "") if self.storyline else ()
        return (self.title, self.body, *(c.label for c in self.choices), *story)

    def modifier_stats(self) -> frozenset[str]:
        """The stats a draft may attach modifiers for: those the template's own use."""
        return frozenset(
            e.stat for c in self.choices for e in c.effects if e.type == MODIFIER and e.stat
        )

    def effect_types(self) -> frozenset[str]:
        return frozenset(e.type for c in self.choices for e in c.effects)

    def needs(self) -> frozenset[str]:
        """Everything the template names: placeholders and effect target words (a pair also
        needs a person)."""
        names = {m for t in self.texts() for m in PLACEHOLDER_RE.findall(t)}
        for choice in self.choices:
            for effect in choice.effects:
                if effect.target == PAIR_WORD:
                    names |= {PAIR_WORD, "person"}
                elif effect.target:
                    names.add(effect.target)
        return frozenset(names)

    def problems(self, catalog: EventCatalog) -> list[str]:
        """This template's own problems against `catalog`, in the order they are reported."""
        out = [p for c in self.choices for e in c.effects if (p := effect_problem(e, catalog))]
        if self.category not in catalog.categories:
            out.append(f"unknown category {self.category!r}")
        if self.trigger not in catalog.all_triggers:
            out.append(f"unknown trigger {self.trigger!r}")
        keys = [c.key for c in self.choices]
        if keys != list(CHOICE_KEYS[: len(keys)]):
            out.append(f"choices must be keyed A, B[, C] in order, got {keys}")
        unknown = sorted(
            {m for t in self.texts() for m in PLACEHOLDER_RE.findall(t)} - set(catalog.placeholders)
        )
        if unknown:
            out.append(f"unknown placeholders {unknown}")
        types = self.effect_types()
        for kind in catalog.effects:
            if kind.name not in types:
                continue
            if kind.not_minor and self.severities == ("minor",):
                out.append(f"{kind.name} is for major and critical events only")
            if kind.critical_only and not self.is_critical:
                out.append(f"{kind.name} is for critical events only")
        if FOLLOW_UP in types and (not self.is_critical or not self.follow_up):
            out.append("follow_up needs a critical template that names its follow_up")
        if self.follow_up and not self.is_critical:
            out.append("only a critical template names a follow_up")
        if self.trigger == STORYLINE and self.storyline is None:
            out.append("a storyline-triggered template needs a storyline step")
        return out

    @model_validator(mode="after")
    def _check(self) -> EventTemplate:
        keys = [c.key for c in self.choices]
        catalog = type(self).catalog
        if catalog is not None:
            found = self.problems(catalog)
            if found:
                raise ValueError(found[0])
        elif keys != list(CHOICE_KEYS[: len(keys)]):
            raise ValueError(f"choices must be keyed A, B[, C] in order, got {keys}")
        return self


def template_problems(templates: tuple[EventTemplate, ...], catalog: EventCatalog) -> list[str]:
    """Cross-template checks: ids unique; every drawn trigger has a minor template and every
    critical trigger a critical one; every category has every severity; placeholders and
    targets resolvable from the trigger; storyline steps and follow-ups point at scheduled
    templates."""
    problems: list[str] = []
    by_id: dict[str, EventTemplate] = {}
    for t in templates:
        if t.id in by_id:
            problems.append(f"duplicate event template id {t.id!r}")
        by_id[t.id] = t
    for trigger in catalog.drawn:
        drawn = [t for t in templates if t.trigger == trigger]
        if not any("minor" in t.severities for t in drawn):
            problems.append(f"trigger {trigger!r} has no minor template")
    for trigger in (*catalog.crises, *catalog.engine_queued):
        if not any(t.trigger == trigger and t.is_critical for t in templates):
            problems.append(f"trigger {trigger!r} has no critical template")
    critical_triggers = catalog.critical_triggers
    for t in templates:
        if t.is_critical and t.trigger not in critical_triggers:
            problems.append(f"{t.id}: only {list(critical_triggers)} may be critical")
    for category in catalog.categories:
        for severity in SEVERITIES:
            if not any(t.category == category and severity in t.severities for t in templates):
                problems.append(f"category {category!r} has no {severity} template")
    scheduled = catalog.scheduled
    supplies = catalog.supplies
    always = catalog.always
    # Scheduled templates inherit their origin's subject: walk each chain from its start.
    origin: dict[str, str] = {}
    for t in templates:
        if t.trigger in scheduled:
            continue
        nxt = t.storyline.next_template if t.storyline else None
        chain = [nxt] if nxt else []
        if t.follow_up:
            chain.append(t.follow_up)
        for first in chain:
            seen: set[str] = set()
            current: str | None = first
            while current and current not in seen:
                seen.add(current)
                origin.setdefault(current, t.trigger)
                step = by_id.get(current)
                current = step.storyline.next_template if step and step.storyline else None
    for t in templates:
        if t.trigger in catalog.engine_queued or t.trigger in catalog.crises:
            missing = sorted(t.needs() - always - supplies[t.trigger])
            if missing:
                problems.append(f"{t.id}: trigger {t.trigger!r} cannot supply {missing}")
            if t.trigger in catalog.engine_queued:
                continue
        if t.trigger in scheduled and t.id not in origin:
            problems.append(f"{t.id}: scheduled template that nothing schedules")
            continue
        trigger = origin.get(t.id, t.trigger) if t.trigger in scheduled else t.trigger
        missing = sorted(t.needs() - always - supplies.get(trigger, frozenset()))
        if missing:
            problems.append(f"{t.id}: trigger {trigger!r} cannot supply {missing}")
        if t.follow_up:
            follow = by_id.get(t.follow_up)
            if follow is None or follow.trigger != FOLLOW_UP:
                problems.append(f"{t.id}: follow_up {t.follow_up!r} is not a follow_up template")
        story = t.storyline
        if story is None:
            continue
        if (story.step == 1) != (t.trigger != STORYLINE):
            problems.append(f"{t.id}: only step 1 of a storyline is drawn by a trigger")
        if story.step == 1 and not story.title:
            problems.append(f"{t.id}: step 1 of a storyline needs a title")
        if (story.next_template is None) != (story.next_after_turns is None):
            problems.append(f"{t.id}: next_template and next_after_turns go together")
        if story.next_template:
            following = by_id.get(story.next_template)
            if (
                following is None
                or following.storyline is None
                or following.storyline.key != story.key
                or following.storyline.step != story.step + 1
            ):
                problems.append(
                    f"{t.id}: next_template must be step {story.step + 1} of {story.key!r}"
                )
    return problems


def templates_by_id(templates: tuple[EventTemplate, ...]) -> dict[str, EventTemplate]:
    return {t.id: t for t in templates}
