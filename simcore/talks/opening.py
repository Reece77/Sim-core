"""A talk's opening and its draws (generalised from TST's `tst/sim/talks/opening.py`).

What there is to talk about, and the prompts' words, are the game's. The core draws, on a
generator the caller passes in (one stream name per call site, SC-0002), in this order: the
number of prompts, the delegate's factor (only when a delegate holds the talk), and the other
side's receptiveness at each prompt. A talk never opened draws nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Final

import numpy as np

from simcore.kernel.errors import InvalidDataError
from simcore.talks.config import Band, TalksConfig
from simcore.talks.models import Prompt, Talk, TalkHidden

ATTR_MIN: Final = 1.0
ATTR_MAX: Final = 20.0


def skill_factor(
    attrs: Mapping[str, float], weights: Mapping[str, float], band: Band, attr_max: float = ATTR_MAX
) -> float:
    """The speaker's weighted attributes (1..attr_max; a missing one is 1) onto the band."""
    score = sum(attrs.get(k, ATTR_MIN) * w for k, w in weights.items())
    score = min(max(score, ATTR_MIN), attr_max)
    return band.lo + (band.hi - band.lo) * (score - ATTR_MIN) / (attr_max - ATTR_MIN)


def trait_factors(
    traits: Mapping[str, float],
    weights: Mapping[str, tuple[str, float]],
    band: Band,
    attr_max: float = ATTR_MAX,
) -> tuple[tuple[str, float], ...]:
    """HIDDEN: each move's personality factor, 1 + weight x (trait - middle) / half-span, within
    the band, sorted by move. A missing trait sits at the middle (factor 1)."""
    mid = (attr_max + ATTR_MIN) / 2
    span = (attr_max - ATTR_MIN) / 2
    out = []
    for move, (trait, weight) in sorted(weights.items()):
        value = traits.get(trait, mid)
        out.append((move, band.clamp(1 + weight * (value - mid) / span)))
    return tuple(out)


def draw_count(gen: np.random.Generator, band: Band) -> int:
    """A whole number in [lo, hi], one draw."""
    return int(gen.integers(int(band.lo), int(band.hi), endpoint=True))


def draw_factors(gen: np.random.Generator, n: int, band: Band) -> tuple[float, ...]:
    """n factors in [lo, hi), one draw each."""
    return tuple(band.lo + (band.hi - band.lo) * float(gen.random()) for _ in range(n))


def delegate_skill(gen: np.random.Generator, base: float, cfg: TalksConfig) -> float:
    """A delegate's factor: their own (`skill_factor`) moved by up to delegate_noise x the
    band's width, within the band; one draw."""
    lo, hi = cfg.skill.lo, cfg.skill.hi
    noise = (hi - lo) * cfg.delegate_noise * (2 * float(gen.random()) - 1)
    return cfg.skill.clamp(base + noise)


def open_talk(
    gen: np.random.Generator,
    cfg: TalksConfig,
    kind: str,
    key: tuple[int, ...],
    turn: int,
    prompts: Sequence[Prompt],
    skill: float,
    *,
    delegated: bool = False,
    traits: tuple[tuple[str, float], ...] = (),
    flags: tuple[str, ...] = (),
    gain: float = 1.0,
) -> Talk:
    """A talk on the first n of the game's candidate prompts (n drawn from the kind's band, at
    most as many as there are), renumbered from 0. With `delegated`, `skill` is the delegate's
    own factor and is moved by their draw."""
    if not prompts:
        raise InvalidDataError("a talk needs at least one prompt")
    k = cfg.kinds[kind]
    n = min(draw_count(gen, k.prompts), len(prompts))
    if delegated:
        skill = delegate_skill(gen, skill, cfg)
    chosen = tuple(replace(p, n=i) for i, p in enumerate(prompts[:n]))
    return Talk(
        kind=kind,
        key=key,
        opened_turn=turn,
        prompts=chosen,
        hidden=TalkHidden(
            receptiveness=draw_factors(gen, len(chosen), cfg.receptiveness),
            skill=skill,
            traits=traits,
        ),
        flags=flags,
        gain=gain,
    )
