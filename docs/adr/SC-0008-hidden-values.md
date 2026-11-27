# SC-0008: Hidden values

**Status:** accepted (2026-11-27) · **Release:** 0.1.0 · **Makes mechanical:** TST ADR-0007, ADR-0023 section 3, both games' CLAUDE.md "Never"

## Decision

1. A field holding a true value the player must not see is declared with `hidden_field()` (dataclass metadata; storage and comparison are unchanged).
2. Anything shown or prompted is a **view**: a frozen dataclass declared with `@view(source=...)`. Declaring one fails if it has a field marked hidden, a field named like one of its source's hidden fields, or a field whose type is a dataclass with hidden fields that is not itself a view.
3. `check_public(value)` walks any value and fails on an instance of a type with hidden fields.
4. **Prompts are built from an allowlist** (`simcore_llm.prompts.PublicFacts`): plain values, sequences of them and registered views only, rendered in sorted order. The player's own text is quoted as a quotation (`quote_player`), never inserted as an instruction (ADR-0023 section 6).
5. The guard plants sentinel values in every hidden field of the Plaza-shaped consumer (an informant's loyalty, councillors' ambition, a case's true odds), builds a prompt from its public facts and asserts none appears, and that passing a hidden record is refused.

## Consequences

- A game's API response models should be views or built from them; SC-2 and SC-3 mark PT's and TST's hidden fields (potential, hidden traits, true grades, true odds).
