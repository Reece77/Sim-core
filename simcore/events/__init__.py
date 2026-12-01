"""The events framework (0.4, SC-0014): the director, slots, severity caps, storylines,
triggers, effects, templates and rendering, colleague relationships, modifiers and the
content-rule registry. Lifted from PT `ptk/sim/events/` (itself ported from TST's).

An event's *subject* is a fixed set of general reference slots (an entity, people, a unit, a
party, a project, an area, months and an amount); its effects name *targets* as strings whose
kinds the game declares (`TargetScheme`). The game supplies triggers, effect handlers, the
template vocabulary (`EventCatalog`), the names placeholders render to, and content rules; the
core holds the machinery and draws on a stream the game names.
"""
