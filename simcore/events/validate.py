"""Drafts (TST formulas.md 16.3-16.4; TST ADR-0005 section 3): a template's own draft of an
event, and the check every draft passes before it is accepted. Pure: the game's event service
calls these around its LLM adapter.

Lifted from PT `ptk/events/validator.py` and `ptk/events/drafts.py` (ported from TST's);
changed: the effects, targets and their limits are the catalog's and the target scheme's; the
content rules (`simcore.events.content`) replace PT's real-person check, and a game's text
rules (its own content rules) can reject a draft's words.

A draft is untrusted JSON. Unknown effects and targets outside the eligible list are dropped,
values are clamped to the severity's caps, the body and summary are cut to their word limits,
and a draft without two valid choices is rejected (the service retries once, then uses the
template). A draft that gives an eligible target an effect a content rule refuses, or whose
words a text rule refuses, is rejected.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from simcore.events.catalog import FOLLOW_UP, MODIFIER, EventCatalog, TargetScheme
from simcore.events.config import CapTerms
from simcore.events.content import ALLOW_ALL, BoundContent
from simcore.events.formulas import clamp_effect, clamp_modifier, share_value
from simcore.events.models import Effect, EventChoice, GameEvent, Severity
from simcore.events.render import render
from simcore.events.templates import CHOICE_KEYS, EventTemplate

TITLE_CHARS: Final = 120  # tunable-exempt: inbox title width
LABEL_CHARS: Final = 80  # tunable-exempt: button text width
MIN_CHOICES, MAX_CHOICES, MAX_EFFECTS = 2, 3, 3  # tunable-exempt: TST 16.3
AMOUNT: Final = "amount"  # the placeholder a template's first money effect fills
PAIR = 2  # tunable-exempt: two people


@dataclass(frozen=True, slots=True)
class ValidatedEvent:
    title: str
    body: str
    choices: tuple[EventChoice, ...]
    summary: str | None
    dropped: int  # effects dropped or values clamped, for the call log


@dataclass(frozen=True, slots=True)
class Rejection:
    reason: str


@dataclass(frozen=True, slots=True)
class DraftRules:
    """The catalog, target words, caps and word limits a draft is held to."""

    catalog: EventCatalog
    scheme: TargetScheme
    caps: CapTerms
    body_words: int
    summary_words: int


def allowed_effects(
    template: EventTemplate,
    severity: Severity,
    targets: tuple[str, ...],
    catalog: EventCatalog,
    scheme: TargetScheme,
) -> list[str]:
    """Effects this event may carry (16.3): the catalog, less not-minor ones on a minor event,
    critical-only ones below critical, template-only ones the template does not use, a
    follow-up unless critical with a follow-up template, modifiers unless the template uses
    one, and any effect with no eligible target."""
    kinds = {t.partition(":")[0] for t in targets} | ({""} if severity == "critical" else set())
    template_types = template.effect_types()
    out = []
    for kind in catalog.effects:
        name = kind.name
        if kind.not_minor and severity == "minor":
            continue
        if kind.critical_only and severity != "critical":
            continue
        if kind.template_only and name not in template_types:
            continue
        if name == FOLLOW_UP and (severity != "critical" or not template.follow_up):
            continue
        if name == MODIFIER and not template.modifier_stats():
            continue
        if scheme.kinds_of_words(kind.targets) & kinds:
            out.append(name)
    return out


def _modifier(
    item: Mapping[str, Any],
    target: str,
    value: float,
    template: EventTemplate,
    severity: Severity,
    rules: DraftRules,
) -> Effect | None:
    """A modifier effect from the draft: its stat must be one the template's own modifiers
    use, for a target that stat accepts; value and months are clamped (23.2)."""
    stat, months = item.get("stat"), item.get("months")
    if not isinstance(stat, str) or stat not in template.modifier_stats():
        return None
    if isinstance(months, bool) or not isinstance(months, int):
        return None
    words = rules.scheme.kinds_of_words(rules.catalog.modifier_stats[stat])
    if (target.partition(":")[0] if target else "") not in words:
        return None
    value_pct, months = clamp_modifier(value, months, severity, rules.caps)
    return None if value_pct == 0 else Effect(MODIFIER, target, value_pct, stat, months)


def _words(text: str, limit: int) -> str:
    words = text.split()
    return text.strip() if len(words) <= limit else " ".join(words[:limit]) + "…"


def validate_draft(
    draft: Any,
    *,
    template: EventTemplate,
    severity: Severity,
    targets: tuple[str, ...],
    cash_base_cents: int,
    rules: DraftRules,
    content: BoundContent = ALLOW_ALL,
) -> ValidatedEvent | Rejection:
    """Check one draft of an event (`targets`: its eligible list)."""
    if not isinstance(draft, dict):
        return Rejection("the draft is not a JSON object")
    title, body = draft.get("title"), draft.get("body")
    if not isinstance(title, str) or not title.strip():
        return Rejection("missing title")
    if not isinstance(body, str) or not body.strip():
        return Rejection("missing body")
    raw_choices = draft.get("choices")
    if not isinstance(raw_choices, list):
        return Rejection("choices must be a list")
    catalog, scheme = rules.catalog, rules.scheme
    allowed = set(allowed_effects(template, severity, targets, catalog, scheme))
    listed = set(targets)
    eligible = listed | ({""} if FOLLOW_UP in allowed else set())
    dropped = 0
    choices: list[EventChoice] = []
    for raw in raw_choices[:MAX_CHOICES]:
        if not isinstance(raw, dict):
            dropped += 1
            continue
        label = raw.get("label")
        if not isinstance(label, str) or not label.strip():
            dropped += 1
            continue
        effects: list[Effect] = []
        found = raw.get("effects")
        raw_effects: list[Any] = found if isinstance(found, list) else []
        for item in raw_effects:
            if len(effects) >= MAX_EFFECTS or not isinstance(item, dict):
                dropped += 1
                continue
            kind, target, value = item.get("type"), item.get("target", ""), item.get("value", 0)
            if isinstance(kind, str) and isinstance(target, str) and target in listed:
                reason = content.refuse_effect(kind, target)
                if reason is not None:
                    return Rejection(reason)
            if kind not in allowed or not isinstance(target, str) or target not in eligible:
                dropped += 1
                continue
            effect_kind = catalog.effect(str(kind))
            if effect_kind is None:  # pragma: no cover - allowed names are the catalog's
                dropped += 1
                continue
            words = scheme.kinds_of_words(effect_kind.targets)
            if (target.partition(":")[0] if target else "") not in words:
                dropped += 1
                continue
            if effect_kind.valueless:
                effects.append(Effect(effect_kind.name, target, 0.0))
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                dropped += 1
                continue
            if effect_kind.name == MODIFIER:
                modifier = _modifier(item, target, float(value), template, severity, rules)
                if modifier is None:
                    dropped += 1
                    continue
                if (modifier.value, modifier.months) != (float(value), item.get("months")):
                    dropped += 1
                effects.append(modifier)
                continue
            raw_value = float(value) * (catalog.money_scale if effect_kind.money else 1)
            clamped = clamp_effect(
                catalog, effect_kind.name, raw_value, severity, rules.caps, cash_base_cents
            )
            if clamped != raw_value:
                dropped += 1
            if clamped == 0:
                continue
            effects.append(Effect(effect_kind.name, target, clamped))
        do_nothing = not effects and raw.get("do_nothing") is True
        choices.append(
            EventChoice(
                CHOICE_KEYS[len(choices)], label.strip()[:LABEL_CHARS], tuple(effects), do_nothing
            )
        )
    if len(choices) < MIN_CHOICES:
        return Rejection(f"needs {MIN_CHOICES} or {MAX_CHOICES} valid choices")
    summary = draft.get("storyline_summary")
    out = ValidatedEvent(
        title=title.strip()[:TITLE_CHARS],
        body=_words(body, rules.body_words),
        choices=tuple(choices),
        summary=_words(summary, rules.summary_words)
        if isinstance(summary, str) and summary.strip()
        else None,
        dropped=dropped,
    )
    words_said = (
        out.title,
        out.body,
        *(c.label for c in out.choices),
        *((out.summary,) if out.summary else ()),
    )
    reason = content.refuse_texts(words_said)
    return Rejection(reason) if reason is not None else out


def target_string(
    event: GameEvent, word: str, scheme: TargetScheme, head_id: int | None
) -> str | None:
    """A template target word as an eligible-list entry for this event; None if it cannot be
    named (the effect is then left out of the draft)."""
    eid = event.entity_id
    people = event.person_ids
    if word == scheme.person:
        return f"{scheme.person}:{people[0]}" if people else None
    if word == scheme.other:
        return f"{scheme.person}:{people[1]}" if len(people) > 1 else None
    if word == scheme.pair:
        if len(people) >= PAIR:
            a, b = sorted(people[:PAIR])
        elif people and head_id is not None and people[0] != head_id:
            a, b = sorted((head_id, people[0]))
        else:
            return None
        return f"{scheme.pair}:{a}-{b}"
    if word == scheme.unit:
        if event.unit_id is not None:
            return f"{scheme.unit}:{event.unit_id}"
        return f"{scheme.entity}:{eid}"
    if word == scheme.entity:
        return f"{scheme.entity}:{eid}"
    if scheme.party is not None and word == scheme.party:
        return f"{scheme.party}:{event.party_id}" if event.party_id is not None else None
    if scheme.project is not None and word == scheme.project:
        return f"{scheme.project}:{event.project_id}" if event.project_id is not None else None
    if word in scheme.extras:
        return word
    return ""  # follow_up


def template_draft(
    event: GameEvent,
    template: EventTemplate,
    names: Mapping[str, str],
    *,
    rules: DraftRules,
    head_id: int | None,
    content: BoundContent = ALLOW_ALL,
    amount_text: Callable[[float], str] | None = None,
) -> dict[str, Any]:
    """A template's own draft for one event (16.4), in the JSON shape the LLM returns: the
    offline mode, the fallback, and what a mock adapter starts from. Values are in the
    effect's units, money in major units. An effect a content rule refuses is left out, and a
    choice left without effects says so. `amount_text` writes the first money effect into the
    `{amount}` placeholder when the subject has no amount."""
    catalog = rules.catalog
    filled = dict(names)
    first_cost = next(
        (
            share_value(catalog, e.type, e.share, event.severity, rules.caps, event.cash_base_cents)
            for c in template.choices
            for e in c.effects
            if catalog.is_money(e.type)
        ),
        None,
    )
    if amount_text is not None and first_cost is not None and AMOUNT not in filled:
        filled[AMOUNT] = amount_text(first_cost)
    choices = []
    for choice in template.choices:
        effects = []
        for spec in choice.effects:
            target = target_string(event, spec.target, rules.scheme, head_id)
            if target is None:
                continue
            if content.refuse_effect(spec.type, target) is not None:
                continue
            value = share_value(
                catalog, spec.type, spec.share, event.severity, rules.caps, event.cash_base_cents
            )
            if catalog.is_money(spec.type):
                value = value / catalog.money_scale
            effect: dict[str, Any] = {"type": spec.type, "target": target, "value": value}
            if spec.type == MODIFIER:
                effect |= {"stat": spec.stat, "months": spec.months}
            effects.append(effect)
        choices.append(
            {
                "key": choice.key,
                "label": render(choice.label, filled),
                "effects": effects,
                **({"do_nothing": True} if choice.do_nothing or not effects else {}),
            }
        )
    summary = render(template.storyline.summary, filled) if template.storyline else ""
    return {
        "title": render(template.title, filled),
        "body": render(template.body, filled),
        "choices": choices,
        "storyline_summary": summary,
    }
