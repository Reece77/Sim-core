# SC-0007: Cases and governing bodies

**Status:** accepted (2026-11-27) · **Release:** 0.1.0 (the plan listed 0.2; see context)

## Context

The plan put the case machinery and the governing body in 0.2, drawn from PT's `risk/` and `partnership/` during SC-2. Reece's SC-1 instructions require each of Plaza's five requirements to be exercised by a test with a stub third consumer, which needs both to exist. They are new code written from the seeds, not moved code, so building them now moves no game's draw.

## Decision

1. **Cases** (`simcore.cases`). A `CaseKind` declares stages (each with a length range and the responses allowed there), the shown odds band, the warning window and its outcomes with their effects (`Effect`s, applied through the game's `EffectRegistry`). The true odds are the game's, computed by its own formula, and **hidden**; `CaseView` shows a range that always contains them. Stages run in order and never skip; a response shifts the odds (the range moves with them) or ends the case. Draws come from one generator a case a month, from the game's stream: the range's placement and the first stage's length at opening, a stage's length at each step, the outcome at the end.
2. **Governing bodies** (`simcore.governance`). A `Body` has members with integer weights and a confidence in the leader (0..100, clamped). A `Motion` passes when `yes * 10000 >= threshold_bp * cast` (exact; nobody voting fails it). Each ballot is utility plus noise, the noise drawn per (motion, member) from the game's stream (`ballot_noise`), so a tally does not depend on member order; `fixed` gives a proposer's or subject's vote. `remove_leader` leaves a vacancy; `succeed` fills it with the best-rated eligible member (ties to the lower id) or leaves a **defined vacancy** (`vacant_since`).
3. PT's three risk cases and its partnership, TST's regulation cases and board, and Plaza's investigations and council are consumers. Compensation, capital and tribute rules stay each game's. PT keeps its own `risk/` and `partnership/` until SC-2 moves them onto these with its snapshots unchanged (or cuts the move to 0.3 if they cannot stay unchanged).

## Known gap (for SC-2)

PT's risk cases draw floats in their own order, so they cannot run on 0.1's draws unchanged. SC-2 adds a per-kind draw policy (a minor release) or cuts the move to 0.3; PT's vote noise and pass rule already match `ballot_noise` and `tally`, but PT weighs ballots by float points where `Body` takes integers: SC-2 shows they are whole or widens the weight (docs/adoption.md).
