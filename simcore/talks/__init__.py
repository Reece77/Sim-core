"""Conversations (1.1, SC-0023): bounded talks and meetings, whose moves the engine checks
and whose effects it clamps.

Lifted from TST's talks and meetings (TST formulas 59 and 61, ADR-0023) and generalised for a
second caller, PT's conversations (PT-M28):

- `config`: the shared YAML schemas: a kind's closed move set, its published effect tables, the
  flags a move needs, and its named outputs with their steps (a game's balance file holds them
  under its own keys);
- `models`: a talk's records; the other side's receptiveness, the speaker's factor and the
  personality factors are hidden fields, and `TalkView` is the talk's public view;
- `engine`: the moves' checks, the answers' public strength, the hidden scaling and the
  talk's outcome; skipping gives today's outcome, and a replay of stored moves needs no LLM;
- `opening`: a talk's draws, on a generator the caller passes in (sim-core adds no stream);
- `bounds`: the outcome's re-check before a game applies it;
- `meetings`: the meeting pattern: several parties with hidden priorities over topics, one
  agenda item each, every party's change clamped to its step.

The engine decides what can happen; a player's choice, or an LLM's scoring of free text, only
names moves from the closed set, and an invalid move is `neutral`. Every value an outcome holds
lies within the step its data sets, so no conversation moves anything further than the data
allows.

**Experimental (1.1, SC-0023):** outside the interface freeze (`simcore._experimental`). It may
change in any 1.x minor release, with a CHANGELOG note. It joins the freeze when a second game
(TST, on adopting it) runs it.
"""
