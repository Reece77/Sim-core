"""The event director (TST formulas.md 16.1, 16.6, 23.3; TST ADR-0005): phase 12 decides how
many events next month brings, which templates, about whom, and how severe.

Lifted from PT `ptk/sim/events/director.py` (ported from TST's). The machinery is general:
slots, the count, weighted picks without replacement, severity, cooldowns (template, person,
and the game's party and project cooldowns), the critical gap, storylines, follow-ups and
engine-queued events, and the eligible target list. What is happening in the game is its
`DirectorWorld`: its triggers and crises, its draws per subject, how a subject's missing slots
are filled, the names placeholders render to. Content rules (`simcore.events.content`) may
refuse a template for some people.

Draws, on the stream the game names with key (turn,), in this order: the count; the game's
pre-pick draws (`DirectorWorld.draws`, PT's per-project draws); one uniform per pick; then
one tone draw per queued event in queue order (follow-ups and engine events, storyline steps,
the crisis, then the picks). Follow-ups, engine-queued events and due storyline steps are
queued first and always arrive; the drawn count fills whatever slots remain.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Final, Protocol

import numpy as np

from simcore.events.catalog import EventCatalog, TargetScheme
from simcore.events.config import DirectorTerms, SlotCooldowns
from simcore.events.content import ALLOW_ALL, BoundContent
from simcore.events.formulas import candidate_weight, severity_for
from simcore.events.models import (
    EventRequest,
    EventsState,
    GameEvent,
    QueuedEvent,
    Severity,
    Storyline,
    Tone,
    with_event,
    with_queued,
    with_storyline,
)
from simcore.events.render import render
from simcore.events.templates import EventTemplate
from simcore.kernel.rng import RngFactory

BP = 10_000  # tunable-exempt: basis-point scale
PAIR = 2  # tunable-exempt: two people
MONTHS_WORD: Final = "months"  # the placeholder naming a subject's months


@dataclass(frozen=True, slots=True)
class Subject:
    """What one event is about (from a trigger hit, a storyline or a queued event): the
    subject slots of `GameEvent`, in its order."""

    person_ids: tuple[int, ...] = ()
    unit_id: int | None = None
    party_id: int | None = None
    project_id: int | None = None
    area: str | None = None
    months: int | None = None
    amount_cents: int | None = None


@dataclass(frozen=True, slots=True)
class TriggerHit:
    """A trigger that holds this month, with its strength (0..1) and subject. Hits name who and
    what an event is about, never why (true values stay in the engine)."""

    trigger: str
    strength: float
    person_ids: tuple[int, ...] = ()
    unit_id: int | None = None
    party_id: int | None = None
    project_id: int | None = None
    area: str | None = None
    months: int | None = None
    amount_cents: int | None = None
    critical_ok: bool = False

    @property
    def subject(self) -> Subject:
        return Subject(
            self.person_ids,
            self.unit_id,
            self.party_id,
            self.project_id,
            self.area,
            self.months,
            self.amount_cents,
        )


@dataclass(frozen=True, slots=True)
class Candidate:
    template: EventTemplate
    hit: TriggerHit
    subject: Subject
    severity: Severity
    weight: float


class DirectorWorld(Protocol):
    """What the director asks the game about this month (bound to the game's state)."""

    @property
    def head_id(self) -> int | None:
        """The entity's head (PT: the founder), the other half of a one-person pair."""
        ...

    def trigger_hits(self) -> list[TriggerHit]:
        """Every computed trigger that holds this month, in the catalog's trigger order."""
        ...

    def crisis_hits(self) -> list[TriggerHit]:
        """Crisis hits in the game's fixed order (asked only when the critical slot is free)."""
        ...

    def draws(self, gen: np.random.Generator) -> list[TriggerHit]:
        """The game's pre-pick draws on the director's generator (after the count)."""
        ...

    def fill(self, needs: frozenset[str], subject: Subject) -> Subject | None:
        """The subject with the game's slots the template `needs` filled (PT: a project's
        party and area), or None if something it needs cannot be named."""
        ...

    def unit_of(self, person_id: int) -> int | None: ...

    def names(self, subject: Subject) -> dict[str, str]:
        """The placeholder names for a subject."""
        ...


type _Queued = tuple[
    EventTemplate, Subject, Severity, float, str, Storyline | None, QueuedEvent | None
]


def eligible_targets(
    event: GameEvent, scheme: TargetScheme, head_id: int | None
) -> tuple[str, ...]:
    """The request's eligible list (TST 16.3): the event's people and pair (a lone person
    pairs with the head), its unit, the entity, its party and project, and the extras."""
    out = [f"{scheme.person}:{p}" for p in event.person_ids]
    if len(event.person_ids) >= PAIR:
        a, b = sorted(event.person_ids[:PAIR])
        out.append(f"{scheme.pair}:{a}-{b}")
    elif event.person_ids and head_id is not None and event.person_ids[0] != head_id:
        a, b = sorted((head_id, event.person_ids[0]))
        out.append(f"{scheme.pair}:{a}-{b}")
    if event.unit_id is not None:
        out.append(f"{scheme.unit}:{event.unit_id}")
    out.append(f"{scheme.entity}:{event.entity_id}")
    if event.party_id is not None and scheme.party is not None:
        out.append(f"{scheme.party}:{event.party_id}")
    if event.project_id is not None and scheme.project is not None:
        out.append(f"{scheme.project}:{event.project_id}")
    out.extend(scheme.extras)
    return tuple(out)


def forced_severity(template: EventTemplate) -> Severity:
    """A scheduled event's severity: its highest non-critical one, else critical (an
    engine-queued critical template)."""
    usable = [s for s in template.severities if s != "critical"]
    return usable[-1] if usable else template.severities[0]


def draw_count(gen: np.random.Generator, count_weights: tuple[float, ...]) -> int:
    u = float(gen.random())
    total = 0.0
    for n, w in enumerate(count_weights):
        total += w
        if u < total:
            return n
    return len(count_weights) - 1


def pick(
    gen: np.random.Generator,
    pool: list[Candidate],
    slots: int,
    fill: list[Candidate] | None = None,
) -> list[Candidate]:
    """Draw without replacement by weight; a pick removes its template, anyone, any project
    and any party it names, other starts of its storyline and, if critical, every other
    critical candidate. When the triggered candidates run out and slots remain, the quiet
    `fill` candidates take over (TST 16.1)."""
    chosen: list[Candidate] = []
    for _ in range(slots):
        total = sum(c.weight for c in pool)
        if total <= 0 and fill:
            used = {c.template.id for c in chosen}
            pool, fill = [c for c in fill if c.template.id not in used], None
            total = sum(c.weight for c in pool)
        if total <= 0:
            break
        u = float(gen.random()) * total
        acc = 0.0
        choice = pool[-1]
        for c in pool:
            acc += c.weight
            if u < acc:
                choice = c
                break
        chosen.append(choice)
        story = choice.template.storyline
        people = set(choice.hit.person_ids)
        project, party = choice.subject.project_id, choice.subject.party_id
        pool = [
            c
            for c in pool
            if c.template.id != choice.template.id
            and not (people & set(c.hit.person_ids))
            and not (project is not None and c.subject.project_id == project)
            and not (party is not None and c.subject.party_id == party)
            and not (story and c.template.storyline and c.template.storyline.key == story.key)
            and not (choice.severity == "critical" and c.severity == "critical")
        ]
    return chosen


def queue_event(
    es: EventsState,
    entity_id: int,
    template_id: str,
    due_turn: int,
    *,
    person_ids: tuple[int, ...] = (),
    unit_id: int | None = None,
    party_id: int | None = None,
    project_id: int | None = None,
    area: str | None = None,
) -> EventsState:
    """Queue an engine event (one of the catalog's `engine_queued` templates) for the entity;
    the director shows it in `due_turn`."""
    queued = QueuedEvent(
        id=es.next_queued_id,
        entity_id=entity_id,
        template_id=template_id,
        due_turn=due_turn,
        source_event_id=None,
        person_ids=person_ids,
        unit_id=unit_id,
        party_id=party_id,
        project_id=project_id,
        area=area,
    )
    return with_queued(es, queued)


@dataclass(frozen=True, slots=True)
class Director:
    """A game's director: its catalog, target words, templates (in file order), terms and slot
    cooldowns. `direct` draws on the stream the game names (key (turn,))."""

    catalog: EventCatalog
    scheme: TargetScheme
    templates: tuple[EventTemplate, ...]
    terms: DirectorTerms
    cooldowns: SlotCooldowns = field(default_factory=SlotCooldowns)

    def template(self, template_id: str) -> EventTemplate:
        for template in self.templates:
            if template.id == template_id:
                return template
        raise KeyError(f"unknown event template {template_id!r}")

    # --- subjects -------------------------------------------------------------------------

    def resolve(
        self, world: DirectorWorld, template: EventTemplate, base: Subject
    ) -> Subject | None:
        """Fill in what the template names and the trigger did not; None if it cannot be
        named (no second person, no head to pair a lone person with, the game's slots)."""
        needs = template.needs()
        filled = world.fill(needs, base)
        if filled is None:
            return None
        sc = self.scheme
        unit_id = filled.unit_id
        if unit_id is None and base.person_ids and sc.unit in needs:
            unit_id = world.unit_of(base.person_ids[0])
        if sc.other in needs and len(base.person_ids) < PAIR:
            return None
        if sc.person in needs and not base.person_ids:
            return None
        head = world.head_id
        if sc.pair in needs and len(base.person_ids) < PAIR and head is None:
            return None
        if sc.pair in needs and len(base.person_ids) < PAIR and base.person_ids == (head,):
            return None
        if MONTHS_WORD in needs and base.months is None:
            return None
        return replace(filled, unit_id=unit_id)

    # --- candidates -----------------------------------------------------------------------

    def _recent(
        self, es: EventsState, entity_id: int, next_month: int, turns: int
    ) -> list[GameEvent]:
        return [e for e in es.events if e.entity_id == entity_id and e.turn > next_month - turns]

    def candidates(
        self,
        es: EventsState,
        entity_id: int,
        turn: int,
        hits: list[TriggerHit],
        world: DirectorWorld,
        content: BoundContent = ALLOW_ALL,
    ) -> list[Candidate]:
        """Every (template, hit) with its severity and 16.1 weight, in template order, then hit
        order. Zero weights are kept out."""
        t = self.terms
        next_month = turn + 1
        recent_templates = {
            e.template_id
            for e in self._recent(es, entity_id, next_month, t.template_cooldown_turns)
        }
        recent_people = {
            p
            for e in self._recent(es, entity_id, next_month, t.person_cooldown_turns)
            for p in e.person_ids
        }
        recent_projects = {
            e.project_id
            for e in self._recent(es, entity_id, next_month, self.cooldowns.project)
            if e.project_id
        }
        recent_parties = {
            e.party_id
            for e in self._recent(es, entity_id, next_month, self.cooldowns.party)
            if e.party_id
        }
        last_month = {e.category for e in es.events if e.entity_id == entity_id and e.turn == turn}
        critical_ok = not any(
            e.severity == "critical"
            for e in self._recent(es, entity_id, next_month, t.critical_gap_turns)
        )
        active = [s for s in es.storylines if s.entity_id == entity_id and s.status == "active"]
        drawn = self.catalog.drawn
        out: list[Candidate] = []
        for template in self.templates:
            if template.trigger not in drawn:
                continue
            story = template.storyline
            if story is not None and (
                len(active) >= t.max_storylines or any(s.key == story.key for s in active)
            ):
                continue
            for hit in hits:
                if hit.trigger != template.trigger:
                    continue
                if not content.allows_subject(template, hit.person_ids):
                    continue
                severity = severity_for(
                    hit.strength,
                    template.severities,
                    critical_ok=hit.critical_ok and critical_ok,
                    major_from=t.major_from,
                )
                if severity is None:
                    continue
                subject = self.resolve(world, template, hit.subject)
                if subject is None:
                    continue
                blocked = (
                    template.id in recent_templates
                    or bool(set(hit.person_ids) & recent_people)
                    or (subject.project_id is not None and subject.project_id in recent_projects)
                    or (subject.party_id is not None and subject.party_id in recent_parties)
                )
                weight = candidate_weight(
                    template.weight,
                    hit.strength,
                    category_used_last_month=template.category in last_month,
                    blocked=blocked,
                    repeat_factor=t.category_repeat_factor,
                )
                if weight > 0:
                    out.append(Candidate(template, hit, subject, severity, weight))
        return out

    def fill_candidates(
        self,
        es: EventsState,
        entity_id: int,
        turn: int,
        hits: list[TriggerHit],
        world: DirectorWorld,
        content: BoundContent = ALLOW_ALL,
    ) -> list[Candidate]:
        """Quiet templates as fill for a month whose triggered candidates are all cooling down
        (TST 16.1): minor severity only, same cooldowns and weights; none when the quiet
        trigger already holds, or the catalog has none."""
        quiet_trigger = self.catalog.quiet
        if quiet_trigger is None or any(h.trigger == quiet_trigger for h in hits):
            return []
        quiet = TriggerHit(quiet_trigger, self.terms.fixed(quiet_trigger))
        return [
            replace(c, severity="minor")
            for c in self.candidates(es, entity_id, turn, [quiet], world, content)
            if "minor" in c.template.severities
        ]

    def crisis(
        self, hits: list[TriggerHit], world: DirectorWorld, content: BoundContent = ALLOW_ALL
    ) -> tuple[EventTemplate, TriggerHit, Subject] | None:
        """The first crisis hit with a critical template that can name its subject (23.3)."""
        for hit in hits:
            for template in self.templates:
                if template.trigger != hit.trigger or not template.is_critical:
                    continue
                if not content.allows_subject(template, hit.person_ids):
                    continue
                subject = self.resolve(world, template, hit.subject)
                if subject is not None:
                    return template, hit, subject
        return None

    # --- the month ------------------------------------------------------------------------

    def direct(
        self,
        es: EventsState,
        *,
        entity_id: int,
        turn: int,
        staff_ids: frozenset[int] | set[int],
        world: DirectorWorld,
        rng: RngFactory,
        stream: str,
        cash_base: int,
        content: BoundContent = ALLOW_ALL,
    ) -> tuple[EventsState, tuple[EventRequest, ...]]:
        """Phase 12: next month's events for the entity (16.1), as pending GameEvents, and a
        request for each. `cash_base` is what money effects are capped against (stored on
        each event); storylines whose people are not all in `staff_ids` end first."""
        if not self.templates:
            return es, ()
        t = self.terms
        next_month = turn + 1
        # Storylines end when their people leave (16.6).
        for story in es.storylines:
            if story.status == "active" and any(p not in staff_ids for p in story.person_ids):
                es = with_storyline(es, replace(story, status="ended", ended_turn=turn))

        queue: list[_Queued] = []
        critical_free = not any(
            e.severity == "critical"
            for e in self._recent(es, entity_id, next_month, t.critical_gap_turns)
        )
        for q in es.queued:
            if q.entity_id == entity_id and not q.done and q.due_turn <= next_month:
                template = self.template(q.template_id)
                severity = forced_severity(template)
                if severity == "critical":
                    critical_free = False
                subject = Subject(q.person_ids, q.unit_id, q.party_id, q.project_id, q.area)
                queue.append((template, subject, severity, 1.0, template.trigger, None, q))
        for story in es.storylines:
            if (
                story.entity_id == entity_id
                and story.status == "active"
                and story.next_template
                and story.next_turn is not None
                and story.next_turn <= next_month
            ):
                template = self.template(story.next_template)
                crisis = template.is_critical and critical_free
                critical_free = critical_free and not crisis
                subject = Subject(
                    story.person_ids, story.unit_id, story.party_id, story.project_id, story.area
                )
                step: Severity = "critical" if crisis else forced_severity(template)
                if step == "critical" and not crisis:
                    step = "major"  # the critical slot is taken: the step arrives as major
                queue.append((template, subject, step, 1.0, "storyline", story, None))

        gen = rng.stream(turn, stream)
        count = draw_count(gen, t.count_weights)
        crises = world.crisis_hits() if critical_free else []
        crisis_found = self.crisis(crises, world, content)
        if crisis_found is not None:
            template, hit, subject = crisis_found
            queue.append((template, subject, "critical", hit.strength, hit.trigger, None, None))
            critical_free = False
        hits = world.trigger_hits() + world.draws(gen)
        pool = self.candidates(es, entity_id, turn, hits, world, content)
        if not critical_free:  # this month's critical slot is taken
            pool = [c for c in pool if c.severity != "critical"]
        fill = self.fill_candidates(es, entity_id, turn, hits, world, content)
        for c in pick(gen, pool, max(0, count - len(queue)), fill):
            queue.append(
                (c.template, c.subject, c.severity, c.hit.strength, c.hit.trigger, None, None)
            )

        requests: list[EventRequest] = []
        for template, subject, severity, strength, trigger, thread, queued in queue:
            tone: Tone = (
                "light" if int(gen.integers(0, BP)) < t.light_tone_chance_bp else "grounded"
            )
            event_id = es.next_event_id
            names = world.names(subject)
            storyline_id = None
            spec = template.storyline
            if spec is not None and thread is None:  # step 1 opens a storyline
                thread = Storyline(
                    id=es.next_storyline_id,
                    entity_id=entity_id,
                    key=spec.key,
                    title=render(spec.title or spec.key, names),
                    step=spec.step,
                    started_turn=next_month,
                    summary=render(spec.summary, names),
                    person_ids=subject.person_ids,
                    unit_id=subject.unit_id,
                    party_id=subject.party_id,
                    project_id=subject.project_id,
                    area=subject.area,
                )
            if spec is not None and thread is not None:
                storyline_id = thread.id
                last = spec.next_template is None
                es = with_storyline(
                    es,
                    replace(
                        thread,
                        step=spec.step,
                        summary=render(spec.summary, names),
                        next_turn=None if last else next_month + (spec.next_after_turns or 0),
                        next_template=spec.next_template,
                    ),
                )
            if queued is not None:
                es = with_queued(es, replace(queued, done=True))
            event = GameEvent(
                id=event_id,
                entity_id=entity_id,
                turn=next_month,
                template_id=template.id,
                category=template.category,
                severity=severity,
                trigger=trigger,
                strength=strength,
                person_ids=subject.person_ids,
                unit_id=subject.unit_id,
                party_id=subject.party_id,
                project_id=subject.project_id,
                area=subject.area,
                months=subject.months,
                amount_cents=subject.amount_cents,
                cash_base_cents=cash_base,
                tone=tone,
                storyline_id=storyline_id,
            )
            es = with_event(es, event)
            requests.append(
                EventRequest(
                    event_id=event_id,
                    entity_id=entity_id,
                    turn=next_month,
                    template_id=template.id,
                    severity=severity,
                    tone=tone,
                    targets=eligible_targets(event, self.scheme, world.head_id),
                    storyline_id=storyline_id,
                )
            )
        return es, tuple(requests)
