"""The talks engine (generalised from TST's `tst/sim/talks/engine.py`, TST formulas 61.1-61.2).
Pure: a talk and a prompt's claimed moves in, a new talk out. An LLM's part ends at the moves;
everything here is the engine's, so the same moves always give the same outcome and a replay
needs no LLM.

Each answer has a published strength in -1..1: the sum of its checked moves' fixed effects (a
topic's table where it differs). The hidden scaling then applies: the other side's personality
factor by move, the speaker's factor (a gain x factor, a loss x (lo + hi - factor)), the other
side's receptiveness at that prompt and the talk's public `gain` on a positive answer. Each
output is the total x its points, clamped to its step.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import replace

from simcore.talks.bounds import bounded, clamp
from simcore.talks.config import NEUTRAL, MoveRules, TalkKind, TalksConfig
from simcore.talks.models import Answer, Move, Outcome, Prompt, Talk, TalkRuleError


def check(
    rules: MoveRules,
    facts: tuple[str, ...],
    flags: Iterable[str],
    claimed: tuple[Move, ...],
    max_moves: int,
) -> tuple[Move, ...]:
    """The engine's checks on claimed moves: one outside the set, one whose required flag is
    absent, or a citing move without a valid fact, is `neutral`. One of each kind, one of each
    exclusive group, at most `max_moves`; never empty."""
    allowed = set(rules.moves)
    have = set(flags)
    out: list[Move] = []
    seen: set[str] = set()
    for m in claimed:
        if len(out) >= max_moves:
            break
        kind = m.kind if m.kind in allowed else NEUTRAL
        if kind in seen:
            continue
        group = next((g for g in rules.exclusive if kind in g), ())
        if seen & set(group):
            continue
        seen.add(kind)
        ok = True
        if kind in rules.requires:
            ok = rules.requires[kind] in have
        if kind in rules.cites:
            ok = ok and m.fact is not None and 0 <= m.fact < len(facts)
        result = Move(kind, m.fact if kind in rules.cites else None) if ok else Move(NEUTRAL)
        if result not in out:  # an unfounded move counts once, as neutral
            out.append(result)
    return tuple(out) or (Move(NEUTRAL),)


def check_moves(
    talk: Talk, kind: TalkKind, prompt: Prompt, claimed: tuple[Move, ...], max_moves: int
) -> tuple[Move, ...]:
    """`check` at one of a talk's prompts: its flags are the prompt's and the talk's."""
    return check(kind, prompt.facts, (*prompt.flags, *talk.flags), claimed, max_moves)


def table(kind: TalkKind, prompt: Prompt) -> dict[str, float]:
    """The published effects at a prompt: the kind's, with its topic's where they differ."""
    return {**kind.effects, **kind.topic_effects.get(prompt.topic, {})}


def strength_public(kind: TalkKind, prompt: Prompt, moves: tuple[Move, ...]) -> float:
    """The moves' fixed effects from the published tables only (no hidden factor): what the
    other side's shown reaction is worded from."""
    t = table(kind, prompt)
    return clamp(sum(t[m.kind] for m in moves), 1.0)


def strength_hidden(
    talk: Talk, kind: TalkKind, prompt: Prompt, moves: tuple[Move, ...], cfg: TalksConfig
) -> float:
    """The moves x the other side's personality factor by move, then the speaker's factor."""
    t = table(kind, prompt)
    traits = dict(talk.hidden.traits)
    raw = clamp(sum(t[m.kind] * traits.get(m.kind, 1.0) for m in moves), 1.0)
    f = talk.hidden.skill
    lo, hi = cfg.skill.lo, cfg.skill.hi
    return raw * f if raw >= 0 else raw * (lo + hi - f)


def play(talk: Talk, claimed: tuple[Move, ...], cfg: TalksConfig) -> Talk:
    """One answer to the next prompt; after the last, the talk is done and its outcome set."""
    if talk.status != "open":
        raise TalkRuleError(f"this talk is over ({talk.status})")
    prompt = talk.next_prompt
    if prompt is None:
        raise TalkRuleError("every prompt has been answered")
    kind = cfg.kinds[talk.kind]
    moves = check_moves(talk, kind, prompt, claimed, cfg.max_moves)
    answer = Answer(prompt.n, claimed, moves, strength_public(kind, prompt, moves))
    out = replace(talk, answers=(*talk.answers, answer))
    if out.next_prompt is None:
        out = replace(out, status="done", outcome=outcome(out, cfg))
    return out


def used(talk: Talk, kinds: Iterable[str]) -> int:
    """How often the answers' checked moves include any of `kinds`."""
    wanted = set(kinds)
    return sum(1 for a in talk.answers for m in a.moves if m.kind in wanted)


def scaled(talk: Talk, cfg: TalksConfig) -> list[float]:
    """Each answer's effect after the hidden scaling and the talk's public gain."""
    kind = cfg.kinds[talk.kind]
    prompts = {p.n: p for p in talk.prompts}
    out = []
    for i, a in enumerate(talk.answers):
        s = strength_hidden(talk, kind, prompts[a.n], a.moves, cfg) * talk.hidden.receptiveness[i]
        out.append(s * talk.gain if s > 0 else s)
    return out


def outcome(talk: Talk, cfg: TalksConfig) -> Outcome:
    """What the talk did: each output's total x points, within its step."""
    kind = cfg.kinds[talk.kind]
    total = sum(scaled(talk, cfg))
    counts = Counter(m.kind for a in talk.answers for m in a.moves)
    return Outcome(
        values=tuple(
            (name, bounded(total * o.points, o.step)) for name, o in sorted(kind.outputs.items())
        ),
        used=tuple(sorted(counts.items())),
    )


def skip(talk: Talk) -> Talk:
    """Skipping gives today's outcome: nothing the talk would have moved moves."""
    if talk.status != "open":
        raise TalkRuleError(f"this talk is over ({talk.status})")
    return replace(talk, status="skipped", outcome=None)


def replay(talk: Talk, rounds: tuple[tuple[Move, ...], ...], cfg: TalksConfig) -> Talk:
    """The talk after stored answers (their claimed moves): no LLM, same result."""
    for claimed in rounds:
        talk = play(talk, claimed, cfg)
    return talk


def fixed_rounds(talk: Talk, moves: tuple[Move, ...]) -> tuple[tuple[Move, ...], ...]:
    """The same moves at every prompt: how a delegate holds a talk by rule (TST 61.2)."""
    return tuple(moves for _ in talk.prompts)
