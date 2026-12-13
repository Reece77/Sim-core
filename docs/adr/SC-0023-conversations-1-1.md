# SC-0023: 1.1, conversations (`simcore.talks`)

**Status:** accepted (Reece's PT-M28 brief, 2026-12-12: "TST's talks and the meeting pattern, as `sim-core` 1.1, an additive minor release under SC-0022's freeze") · **Release:** 1.1.0 · **Builds on:** SC-0022 (what a 1.x minor may add), SC-0008 (hidden values), SC-0002 (streams) · **Design note:** PT's `docs/research/conversations.md`

## Context

TST's v6 made the moments that matter into conversations: press interviews, crisis conferences and one-to-ones (TST formulas 61), and board meetings, earnings calls and investor days (TST formulas 59). The engine decides what can happen. The player's answer, or an LLM's scoring of free text, only names moves from a closed set, and every effect is clamped to its kind's step (TST ADR-0023). Partner Track's PT-M28 builds six conversations on the same engine: a pitch, a lateral interview, a pay talk, merger talks, a client crisis and a rainmaker's talk.

The plan's rule of two (`docs/sim-core-plan.md`) lists talks and meetings as later, until two games run them. PT-M28's brief names sim-core 1.1 as the vehicle anyway, so PT runs the core's engine rather than a third copy. TST keeps its own until it adopts this one.

## Decisions

1. **`simcore.talks`** has six modules:
   - **`config`**: Pydantic schemas.
     - `MoveRules` holds a closed move set that includes `neutral`; `requires` (a move needs a flag); `cites` (a move must cite a fact by index); and `exclusive` groups.
     - `TalkKind` adds the published effect table, per-topic tables, personality weights by move, the band of prompts a talk takes, and named `Output`s, each with `points` and `step`.
     - `TalksConfig` holds the skill band, the trait band, the receptiveness band, a delegate's noise, `max_moves` and the kinds.
     - `MeetingKind` and `MeetingsConfig` do the same for the meeting pattern.
     - A table outside [-1, 1], a missing move, or a rule naming a move outside the set fails at load.
   - **`models`**:
     - `Move`, `Prompt` (facts and flags), `Answer`, `Outcome` (values by output name, moves used) and `Talk`;
     - `TalkHidden` holds the hidden draws: receptiveness by prompt, the speaker's factor, and personality factors by move;
     - `TalkView` is the talk's public view;
     - `TalkRuleError` (`code` "talk_rule").
   - **`engine`**: TST's engine with its kinds turned into data.
     - `check` turns into `neutral` a move outside the set, a move whose flag is absent, or a citing move without a valid fact. It counts one move of each kind, one move of each exclusive group, and at most `max_moves`.
     - `strength_public` gives the published strength.
     - `strength_hidden` applies the personality factor, then the speaker's factor: a gain x factor, a loss x (lo + hi - factor).
     - `play` answers the next prompt; `outcome`, `skip`, `replay`, `used` and `fixed_rounds` complete the engine.
     - Each output is the total of the scaled answers x its points, rounded, then clamped to its step.
   - **`opening`**:
     - `skill_factor` and `trait_factors`, from attributes on 1..20;
     - `draw_count`, `draw_factors` and `delegate_skill`;
     - `open_talk`, which takes the first n of the game's candidate prompts.
   - **`bounds`**: `clamp`, `bounded`, `limits`, and `checked` and `checked_deltas`. A game re-checks an outcome with these before applying it.
   - **`meetings`**: TST's board pattern. Items are asked by parties. Each party has hidden priorities over the kind's topics and a receptiveness. The asker feels an answer fully and the others feel `spill` of it, each x relevance x receptiveness. Each party's total is clamped to the step. The module also has `MeetingView`.

2. **What stays with the game:**
   - the subjects, the prompts' words, the counterpart's facts and what each output means;
   - offers made through moves (read from `Outcome.used`);
   - the LLM layer (scoring free text into moves, suggestions and replies) and its reply checks;
   - TST's tone, persona, credibility, guidance and commitments.

   The core holds no game's kinds, so TST's `interview`, `crisis` and `one_to_one`, and PT's six kinds, are each game's data.

3. **Draws on the caller's generator.**
   - The core adds no stream row. A game opens a talk on one of its own streams (one name per call site, SC-0002).
   - A talk draws in this order: the number of prompts, a delegate's factor (only when delegated), then the receptiveness at each prompt.
   - A meeting draws the number of items, then each party's priority noise (one draw per topic), then each party's receptiveness.
   - Only `Generator.integers` and `Generator.random` are used. Both are exact on every platform, and `ExactGenerator` inherits them.
   - A talk that is never opened draws nothing.

4. **Hidden values never leave the engine** (SC-0008).
   - `TalkHidden` and `MeetingHidden` mark every field with `hidden_field()`.
   - `TalkView` and `MeetingView` are the records an API or a prompt may carry.
   - `check_public` refuses a `Talk` or a `Meeting`.
   - The public strength is worded from the published tables only.

5. **Experimental** (SC-0022 decision 2): `simcore.talks` is added to `simcore._experimental`. It is new and has one caller, so it may change in a 1.x minor with a CHANGELOG note. It joins the freeze when TST adopts it in place of its own talks and meetings. Its names are therefore absent from `tests/surface/v1.1.0.json`. The rest of the surface is unchanged from v1.0.0.

6. **`LIFTED` gains `("1.1.0", simcore.talks and its six modules)`.**
   - `LIFTED` is append-only data (SC-0018). A consumer's no-copy guard reads only the entries up to its own pin, so TST's copies (pinned at 0.6.0) and Plaza's pin (0.5.0) are untouched.
   - The changed constant is recorded as an allowance in `tests/surface/v1.1.0.json` (SC-0022 decision 3: an extension that changes no result).

7. **No result moves.** Nothing existing changes. `tests/determinism/` and every fixture consumer's golden files are unchanged. The downstream jobs run each consumer at its recorded ref, with 1.1.0 in place of its pin.

## Verification

- `tests/unit/test_talks.py`:
  - hand-worked talk and meeting outcomes;
  - the move checks;
  - skip and replay;
  - config refusals;
  - `bounds.checked`;
  - the views refusing the hidden draws;
  - the opening draws, pinned on a seeded stream.
- `tests/property/test_talks.py`: for any claimed moves and any hidden draws, every strength lies in -1..1, every output and party change lies within its step, and a replay gives the same result.
- `tests/consumers/test_talks.py`: the three fixture consumers each hold a talk and a meeting of their own, on their own stream.
- `tests/unit/test_surface.py`, `tests/unit/test_lifted.py` and the downstream jobs.

## Consequences

- PT pins 1.1.0 (from 1.0.0 or 0.7.0) to use `simcore.talks`. Pinning it moves none of PT's results until a conversation is held.
- TST adopting `simcore.talks` is a TST session's work. Its tables map onto `TalkKind`, and its tone, persona and credibility stay its own.
- A later minor may lift TST's reply checks into `simcore_llm` once two games run them.
