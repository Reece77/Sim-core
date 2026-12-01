"""Rendering templated log items into inbox text (TST `tst/db/inbox.py` at `3da2f5b`, the
render half; the inbox tables and queries stay each game's).

0.4 (PT-M19a's cut 5): `render` takes any template with a `title` and a `body` (a game's own
data model, such as PT's `InboxTemplate`), and `render_items` gives the player entity's
templated items, rendered, in emission order, for the game to write as its own rows."""

from __future__ import annotations

import string
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from simcore.kernel.log import LogItem
from simcore.kernel.money import format_money

MONEY_SUFFIX = "_cents"
ARTICLE_SPEC = "a"  # "{role:a}" renders "a Designer" or "an Account executive"
# Words that start with a vowel letter but a consonant sound, and the reverse.
CONSONANT_SOUND = ("uni", "use", "usu", "eu", "one")
VOWEL_SOUND = ("hour", "honest", "heir")


class TemplateText(Protocol):
    """What rendering reads of an inbox template (sim-core's `InboxTemplate` or a game's)."""

    @property
    def title(self) -> str: ...

    @property
    def body(self) -> str: ...


@dataclass(frozen=True, slots=True)
class InboxTemplate:
    title: str
    body: str


@dataclass(frozen=True, slots=True)
class RenderedItem:
    """A templated log item with its text, for a game's inbox row."""

    item: LogItem
    template: str
    title: str
    body: str


def indefinite_article(word: str) -> str:
    """'a' or 'an' by the sound of the first word (simple English rules)."""
    lower = word.strip().lower()
    if lower.startswith(VOWEL_SOUND):
        return "an"
    if lower.startswith(CONSONANT_SOUND):
        return "a"
    return "an" if lower[:1] in {"a", "e", "i", "o", "u"} else "a"


class _TemplateFormatter(string.Formatter):
    def format_field(self, value: Any, format_spec: str) -> Any:
        if format_spec == ARTICLE_SPEC:
            text = str(value)
            return f"{indefinite_article(text)} {text}"
        return super().format_field(value, format_spec)


_FORMATTER = _TemplateFormatter()


def render(item: LogItem, templates: Mapping[str, TemplateText]) -> tuple[str, str]:
    """Title and body for a templated log item; *_cents parameters are shown as money."""
    if item.template is None:
        raise ValueError("log item has no template")
    template = templates[item.template]
    params = {
        key: format_money(int(value)) if key.endswith(MONEY_SUFFIX) else value
        for key, value in item.params
    }
    return (
        _FORMATTER.vformat(template.title, (), params),
        _FORMATTER.vformat(template.body, (), params),
    )


def render_items(
    items: Iterable[LogItem], entity_id: int, templates: Mapping[str, TemplateText]
) -> list[RenderedItem]:
    """The entity's templated items, rendered, in emission order (others are turn log only)."""
    out: list[RenderedItem] = []
    for item in items:
        if item.template is None or item.entity_id != entity_id:
            continue
        title, body = render(item, templates)
        out.append(RenderedItem(item, item.template, title, body))
    return out
