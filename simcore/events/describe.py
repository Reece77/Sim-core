"""Event effects as plain words and numbers (TST formulas.md 23.2): the general pieces. Values
are what the choice applies; caps, trigger strengths and hidden values are never shown.

Lifted from PT `ptk/sim/events/describe.py` (ported from TST's): the number and month words,
the possessive, a modifier's sentence and a choice's lines. Each effect type's own sentence is
the game's (`choice_texts` takes it).
"""

from __future__ import annotations

from collections.abc import Callable

from simcore.events.models import Effect, EventChoice

MINUS = chr(0x2212)  # tunable-exempt: a real minus sign
DO_NOTHING = "Do nothing: no effect"
WHOLE = 0.05  # tunable-exempt: display rounding, shown without decimals below this
EVERYONE = "everyone"


def signed(x: float) -> str:
    """+5, -10, +2.5: whole numbers without decimals, others to one decimal place."""
    whole = abs(x - round(x)) < WHOLE
    text = f"{abs(x):.0f}" if whole else f"{abs(x):.1f}"
    return f"{'+' if x >= 0 else MINUS}{text}"


def possessive(name: str) -> str:
    if name == EVERYONE:
        return "Everyone's"
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def months_text(months: int) -> str:
    return f"{months} month{'s' if months != 1 else ''}"


def modifier_text(label: str, place: str, value_pct: float, months: int) -> str:
    """'+5% morale target for Priya Shah for 6 months': `place` is " for <name>" or the
    game's words for the whole entity."""
    return f"{signed(value_pct)}% {label}{place} for {months_text(months)}"


def choice_texts(choice: EventChoice, effect_text: Callable[[Effect], str]) -> list[str]:
    """A choice's lines: each effect in the game's words, or the do-nothing line."""
    if not choice.effects:
        return [DO_NOTHING] if choice.do_nothing else []
    return [effect_text(e) for e in choice.effects]
