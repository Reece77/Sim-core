"""0.4's events framework played by a small fake game in each fixture consumer's own words
(SC-0014): its target words (entity, party, project, extras), its catalog and templates, its
triggers, crises and per-project draws, its effect handlers and its content rules.

The toy state is deliberately tiny: people with morale, a few projects for parties, a cash
figure and the events state. Every consumer plays the same rules; only the words differ, which
is the point: the core never needs to know them.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import ClassVar

import numpy as np

from simcore.events.catalog import EffectKind, EventCatalog, TargetScheme, parse_target
from simcore.events.config import SlotCooldowns
from simcore.events.content import ContentRules
from simcore.events.director import Director, Subject, TriggerHit, eligible_targets
from simcore.events.effects import Applied, EffectHandlers, Resolver
from simcore.events.models import EMPTY_EVENTS, Effect, EventChoice, EventsState, GameEvent
from simcore.events.templates import EventTemplate
from simcore.events.validate import DraftRules, ValidatedEvent, template_draft, validate_draft
from simcore.kernel.rng import RngFactory, StreamTable

STREAM = "events_toy"
TABLE = StreamTable.build({STREAM: 40})


@dataclass(frozen=True)
class Words:
    game: str
    entity: str
    party: str
    project: str
    extras: tuple[str, ...]


WORDS = {
    "pt_like": Words("pt_like", "firm", "client", "matter", ("partnership",)),
    "tst_like": Words("tst_like", "company", "customer", "product", ("board",)),
    "plaza_like": Words("plaza_like", "crew", "contact", "job", ()),
}


@dataclass(frozen=True)
class Terms:
    """A game's events balance, fitting `DirectorTerms` without inheriting."""

    count_weights: tuple[float, ...] = (0.2, 0.5, 0.3)
    category_repeat_factor: float = 0.5
    template_cooldown_turns: int = 2
    person_cooldown_turns: int = 1
    critical_gap_turns: int = 3
    major_from: float = 0.6
    light_tone_chance_bp: int = 2_000
    max_storylines: int = 2
    cash_gain_share: float = 0.5
    caps: dict[str, tuple[float, float, float]] = field(
        default_factory=lambda: {
            "morale_delta": (5.0, 10.0, 20.0),
            "cash_delta": (100.0, 300.0, 1000.0),
            "modifier": (5.0, 10.0, 20.0),
        }
    )
    months: tuple[int, int, int] = (2, 4, 6)
    strengths: dict[str, float] = field(
        default_factory=lambda: {"quiet": 0.3, "big_job": 0.7, "lucky_break": 0.5}
    )

    def cap(self, effect: str, severity: str) -> float:
        return self.caps[effect][("minor", "major", "critical").index(severity)]

    def max_months(self, severity: str) -> int:
        return self.months[("minor", "major", "critical").index(severity)]

    def fixed(self, trigger: str) -> float:
        return self.strengths.get(trigger, 0.0)


@dataclass(frozen=True)
class Toy:
    """The fake game's state."""

    turn: int
    events: EventsState
    morale: tuple[tuple[int, float], ...]  # (person id, morale), sorted
    real: frozenset[int] = frozenset()
    staff: frozenset[int] = frozenset({1, 2, 3, 4})
    projects: tuple[tuple[int, int, int], ...] = ()  # (project id, party id, opened turn)
    leaving: tuple[tuple[int, int], ...] = ((2, 5),)  # (person, the turn they give notice)

    def morale_of(self, pid: int) -> float:
        return dict(self.morale)[pid]


class Host:
    def events_of(self, state: Toy) -> EventsState:
        return state.events

    def with_events(self, state: Toy, events: EventsState) -> Toy:
        return replace(state, events=events)


def catalog_for(w: Words) -> EventCatalog:
    person_words = ("person", "other", "unit", w.entity)
    return EventCatalog(
        categories=("people", "work"),
        triggers=("low_morale", "big_job", "quiet"),
        draws=("lucky_break",),
        crises=("key_exit",),
        engine_queued=("audit",),
        quiet="quiet",
        effects=(
            EffectKind("morale_delta", person_words),
            EffectKind("cash_delta", (w.entity,), money=True),
            EffectKind(
                "resign", ("person", "other"), valueless=True, not_minor=True, template_only=True
            ),
            EffectKind("follow_up", ("",), valueless=True),
            EffectKind("modifier", person_words),
        ),
        modifier_stats={"morale_target": ("person", w.entity)},
        stat_labels={"morale_target": "morale target"},
        placeholders=("person", "other", w.entity, w.party, w.project, "amount", "months"),
        supplies={
            "low_morale": frozenset({"person", "unit"}),
            "big_job": frozenset({"person", w.party, w.project}),
            "lucky_break": frozenset({"person", w.party, w.project}),
            "quiet": frozenset(),
            "key_exit": frozenset({"person"}),
            "audit": frozenset(),
        },
        always=frozenset({w.entity, "amount", *w.extras}),
    )


def _choice(key: str, label: str, *effects: dict[str, object]) -> dict[str, object]:
    if not effects:
        return {"key": key, "label": label, "do_nothing": True}
    return {"key": key, "label": label, "effects": list(effects)}


def template_dicts(w: Words) -> list[dict[str, object]]:
    e, party, project = w.entity, w.party, w.project
    return [
        {
            "id": "morale_talk", "category": "people", "trigger": "low_morale",
            "severities": ["minor", "major"], "weight": 1.0, "title": "{person} is unhappy",
            "body": "A word with {person}.",
            "choices": [
                _choice("A", "Talk", {"type": "morale_delta", "target": "person", "share": 0.5}),
                _choice("B", "Leave it"),
            ],
        },
        {
            "id": "new_work", "category": "work", "trigger": "big_job",
            "severities": ["minor", "major"], "weight": 2.0,
            "title": f"{{{project}}} for {{{party}}}", "body": f"{{{e}}} takes it on.",
            "choices": [
                _choice("A", "Invest", {"type": "cash_delta", "target": e, "share": -0.5}),
                _choice("B", "Coast"),
            ],
        },
        {
            "id": "exit_crisis", "category": "people", "trigger": "key_exit",
            "severities": ["critical"], "weight": 1.0, "title": "{person} is leaving",
            "body": "{person} has an offer.", "restricted": True, "follow_up": "exit_after",
            "choices": [
                _choice(
                    "A", "Let them go",
                    {"type": "resign", "target": "person"}, {"type": "follow_up"},
                ),
                _choice("B", "Counter", {"type": "cash_delta", "target": e, "share": -1.0}),
            ],
        },
        {
            "id": "exit_after", "category": "people", "trigger": "follow_up",
            "severities": ["major"], "weight": 1.0, "title": "After {person}",
            "body": "The team regroups.",
            "choices": [
                _choice("A", "Rally", {"type": "morale_delta", "target": e, "share": 0.4}),
                _choice("B", "Wait"),
            ],
        },
        {
            "id": "quiet_note", "category": "work", "trigger": "quiet",
            "severities": ["minor"], "weight": 1.0, "title": "A quiet month",
            "body": "Nothing pressing.",
            "choices": [
                _choice(
                    "A", "Lift spirits",
                    {"type": "modifier", "target": e, "share": 0.5,
                     "stat": "morale_target", "months": 3},
                ),
                _choice("B", "Rest"),
            ],
        },
        {
            "id": "lucky_start", "category": "work", "trigger": "lucky_break",
            "severities": ["minor"], "weight": 1.0, "title": f"Luck on {{{project}}}",
            "body": "It goes well.",
            "storyline": {"key": "streak", "step": 1, "title": f"The {{{project}}} streak",
             "next_after_turns": 2, "next_template": "lucky_more", "summary": "It began."},
            "choices": [
                _choice("A", "Bank it", {"type": "cash_delta", "target": e, "share": 0.3}),
                _choice("B", "Shrug"),
            ],
        },
        {
            "id": "lucky_more", "category": "work", "trigger": "storyline",
            "severities": ["major"], "weight": 1.0, "title": f"More luck on {{{project}}}",
            "body": "Again.",
            "storyline": {"key": "streak", "step": 2, "summary": "It went on."},
            "choices": [
                _choice("A", "Bank it", {"type": "cash_delta", "target": e, "share": 0.3}),
                _choice("B", "Shrug"),
            ],
        },
        {
            "id": "audit_due", "category": "work", "trigger": "audit",
            "severities": ["critical"], "weight": 1.0, "title": "An audit",
            "body": "The books are checked.",
            "choices": [
                _choice("A", "Pay", {"type": "cash_delta", "target": e, "share": -0.5}),
                _choice("B", "Argue"),
            ],
        },
    ]  # fmt: skip


@dataclass
class ToyWorld:
    """The fake game's answers to the director."""

    state: Toy
    w: Words
    terms: Terms

    @property
    def head_id(self) -> int | None:
        return 1

    def trigger_hits(self) -> list[TriggerHit]:
        s = self.state
        hits = [
            TriggerHit("low_morale", min(1.0, (40 - m) / 40), (pid,), 7)
            for pid, m in s.morale
            if m < 40 and pid in s.staff and pid != 1
        ]
        hits += [
            TriggerHit("big_job", self.terms.fixed("big_job"), (3,), party_id=party,
                       project_id=pid)
            for pid, party, opened in s.projects
            if opened == s.turn
        ]  # fmt: skip
        if not hits:
            hits.append(TriggerHit("quiet", self.terms.fixed("quiet")))
        return hits

    def crisis_hits(self) -> list[TriggerHit]:
        s = self.state
        return [
            TriggerHit("key_exit", 1.0, (pid,), critical_ok=True)
            for pid, when in s.leaving
            if when == s.turn and pid in s.staff
        ]

    def draws(self, gen: np.random.Generator) -> list[TriggerHit]:
        out = []
        for pid, party, _ in self.state.projects:
            if float(gen.random()) < 0.3:
                out.append(
                    TriggerHit("lucky_break", self.terms.fixed("lucky_break"), (4,),
                               party_id=party, project_id=pid)
                )  # fmt: skip
        return out

    def fill(self, needs: frozenset[str], subject: Subject) -> Subject | None:
        parties = {p: party for p, party, _ in self.state.projects}
        party = subject.party_id
        if party is None and subject.project_id is not None:
            party = parties.get(subject.project_id)
        if self.w.project in needs and subject.project_id is None:
            return None
        if self.w.party in needs and party is None:
            return None
        return replace(subject, party_id=party)

    def unit_of(self, person_id: int) -> int | None:
        return 7

    def names(self, subject: Subject) -> dict[str, str]:
        w = self.w
        names = {w.entity: f"The {w.entity}", "amount": "$1"}
        if subject.person_ids:
            names["person"] = f"P{subject.person_ids[0]}"
        if len(subject.person_ids) > 1:
            names["other"] = f"P{subject.person_ids[1]}"
        if subject.party_id is not None:
            names[w.party] = f"{w.party.title()} {subject.party_id}"
        if subject.project_id is not None:
            names[w.project] = f"{w.project.title()} {subject.project_id}"
        return names


def content_rules(w: Words) -> ContentRules[Toy]:
    rules = ContentRules[Toy]()

    @rules.subject_rule
    def _real(state: Toy, template: EventTemplate, people: tuple[int, ...]) -> bool:
        return not (template.restricted and bool(set(people) & state.real))

    @rules.effect_rule
    def _resign(state: Toy, effect_type: str, target: str) -> str | None:
        kind, ids = parse_target(target)
        if effect_type == "resign" and kind == "person" and ids and ids[0] in state.real:
            return "resign may not target a real person"
        return None

    @rules.text_rule
    def _words(state: Toy, texts: tuple[str, ...]) -> str | None:
        return "forbidden words" if any("forbidden" in t.lower() for t in texts) else None

    return rules


@dataclass
class Game:
    w: Words
    catalog: EventCatalog
    scheme: TargetScheme
    templates: tuple[EventTemplate, ...]
    terms: Terms
    content: ContentRules[Toy]

    @property
    def director(self) -> Director:
        return Director(
            self.catalog, self.scheme, self.templates, self.terms,
            SlotCooldowns(party=2, project=3),
        )  # fmt: skip

    def resolver(self) -> Resolver[Toy, int, str]:
        handlers: EffectHandlers[Toy, int, str] = EffectHandlers()
        w = self.w

        def morale(s: Toy, e: GameEvent, f: Effect, kind: str, ids: tuple[int, ...],
                   v: float) -> Applied[Toy, int, str]:  # fmt: skip
            who = (
                {ids[0]}
                if kind == "person" and ids
                else set(s.staff)
                if kind == w.entity
                else set()
            )
            moved = tuple((p, max(0.0, min(100.0, m + v)) if p in who else m) for p, m in s.morale)
            return Applied(replace(s, morale=moved))

        def cash(s: Toy, e: GameEvent, f: Effect, kind: str, ids: tuple[int, ...],
                 v: float) -> Applied[Toy, int, str]:  # fmt: skip
            return Applied(s, (round(v),) if kind == w.entity and round(v) else ())

        def resign(s: Toy, e: GameEvent, f: Effect, kind: str, ids: tuple[int, ...],
                   v: float) -> Applied[Toy, int, str]:  # fmt: skip
            if kind == "person" and ids and ids[0] in s.staff:
                return Applied(replace(s, staff=s.staff - {ids[0]}), (), (f"left {ids[0]}",))
            return Applied(s)

        handlers.register("morale_delta", morale)
        handlers.register("cash_delta", cash)
        handlers.register("resign", resign)
        return Resolver(
            Host(), handlers, self.catalog, self.scheme, self.terms, self.director.template
        )


def make_game(name: str) -> Game:
    w = WORDS[name]
    catalog = catalog_for(w)

    class Template(EventTemplate):
        catalog: ClassVar[EventCatalog | None] = catalog_for(w)

    templates = tuple(Template.model_validate(d) for d in template_dicts(w))
    scheme = TargetScheme(entity=w.entity, party=w.party, project=w.project, extras=w.extras)
    return Game(w, catalog, scheme, templates, Terms(), content_rules(w))


def start_state() -> Toy:
    return Toy(
        turn=0,
        events=EMPTY_EVENTS,
        morale=((1, 70.0), (2, 30.0), (3, 25.0), (4, 60.0)),
        projects=((10, 100, 0), (11, 101, 2), (12, 100, 4)),
    )


def play(game: Game, seed: int, turns: int, state: Toy | None = None) -> tuple[Toy, list[int]]:
    """Each month: the director queues next month's events, the toy's month passes, and the
    month's events are answered with their first choice (all of them, critical included).
    Returns the final state and every money amount the answers posted."""
    rng = RngFactory(seed, TABLE)
    state = state or start_state()
    resolver = game.resolver()
    posted: list[int] = []
    for _ in range(turns):
        content = game.content.bind(state)
        es, _requests = game.director.direct(
            state.events,
            entity_id=1,
            turn=state.turn,
            staff_ids=state.staff,
            world=ToyWorld(state, game.w, game.terms),
            rng=rng,
            stream=STREAM,
            cash_base=10_000,
            content=content,
        )
        state = replace(state, events=es, turn=state.turn + 1)
        written = tuple(
            replace(ev, status="open", choices=_choices(game, ev)) if ev.status == "pending" else ev
            for ev in state.events.events
        )
        state = replace(state, events=replace(state.events, events=written))
        state, entries, _log = resolver.auto_resolve(
            state, 1, state.turn, critical=True, content=game.content.bind(state)
        )
        posted += entries
    return state, posted


def _choices(game: Game, ev: GameEvent) -> tuple[EventChoice, ...]:
    """The template's own words for a pending event (what a game's service would write)."""
    template = game.director.template(ev.template_id)
    rules = DraftRules(game.catalog, game.scheme, game.terms, 80, 40)
    draft = template_draft(ev, template, {}, rules=rules, head_id=1)
    out = validate_draft(
        draft,
        template=template,
        severity=ev.severity,
        targets=eligible_targets(ev, game.scheme, 1),
        cash_base_cents=ev.cash_base_cents,
        rules=rules,
    )
    assert isinstance(out, ValidatedEvent), out
    return out.choices
