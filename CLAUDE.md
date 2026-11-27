# CLAUDE.md — sim-core

Read this file fully before every task. It is the contract between the owner (Reece) and any coding agent working in this repository. It is derived from Tech Startup Tycoon's and Partner Track's CLAUDE.md files, with sim-core's changes.

## 1. What this project is

The shared, pure simulation kernel of Reece's turn-based management games: **Tech Startup Tycoon** (TST, `Reece77/Tech_Executive_Tycoon`), **Partner Track** (PT, `Reece77/LawGame`) and **Plaza** (`Reece77/plaza`). It holds what every game needs and no game's content: seeded streams, integer-cent books, the turn's phase registry, composable state, cases, governing bodies, the interfaces games implement, persistence and LLM helpers, the guard suites and the UI shell.

- Plan of record: `docs/sim-core-plan.md` in `Reece77/LawGame` (accepted by Reece, 2026-11-26).
- Technical decisions: `docs/adr/` (start with `docs/adr/README.md`; inherited TST and PT ADRs are listed there).
- Current task: the brief or instructions that name your SC milestone.

Precedence: sim-core's ADRs, then the inherited ADRs, then the plan. Any other conflict: stop and ask.

## 2. The rules that matter most

1. **`simcore` is pure.** It never imports `simcore_db`, `simcore_llm`, `simcore_testing`, `tests` or any game; never reads the clock; never touches the network or filesystem; never uses the global `random` module or `numpy.random` functions. (TST ADR-0002; guard `tests/unit/test_purity.py`)
2. **No game nouns in `simcore/`.** The core says entity, unit, body, case, book; never firm, partner, matter, client, plaza, product (as a game noun) and so on. (guard `tests/unit/test_no_game_nouns.py`)
3. **Randomness is seeded and derived, and the derivation never changes.** Only `RngFactory.stream(turn, name, *key)`; one stream name per call site; core machinery draws on a stream its caller passes in. Ids follow SC-0002. `tests/determinism/` is never re-recorded.
4. **Money is integer minor units.** Every movement is a balanced `LedgerEntry` in one book and balances within each currency; movement between books is a declared bridge. (SC-0004)
5. **Hidden values never leave the engine.** Mark them with `hidden_field()`; anything shown or prompted is a registered view or a plain value. (SC-0008, TST ADR-0007, ADR-0023)
6. **A change to any result is not a patch.** SemVer with determinism as the contract (SC-0011).

## 3. Scope discipline

- Build only what the current brief lists; better ideas go under "Follow-ups".
- The rule of two: a module enters sim-core when two games run it (or the plan names it). Plaza's five requirements are the exception, by the plan's decision.
- Dependencies: TST ADR-0001's list only (numpy, pydantic; SQLAlchemy and Alembic in the `db` extra; anthropic in the `llm` extra). Ask before adding any.
- Do not reformat files unrelated to the task.

## 4. Repository map

```text
CLAUDE.md  AGENTS.md  README.md  CHANGELOG.md  Makefile  pyproject.toml
docs/adr/          SC-0001 onwards, and the inherited list
docs/adoption.md   what TST and PT change to adopt each release
simcore/           PURE: kernel/ state/ turn/ interfaces/ data/ cases/ governance/
simcore_db/        session, migrate, backup, turn transaction and write lock, inbox render
simcore_llm/       adapter base, Claude, template and mock adapters, settings, prompt allowlist
simcore_testing/   purity scanner, stream call-site check, money guard, golden framework
ui/                the vendored UI shell and its MANIFEST.json
tools/             corpus.py (determinism corpus), ui_manifest.py
tests/             unit/ property/ determinism/ consumers/ golden/ db/ llm/
```

## 5. Commands

```bash
uv sync                          # install (dev group includes the db and llm extras)
make check                       # lint, format check, types, every test, UI manifest. Must pass.
uv run pytest -q -n auto         # tests in parallel
uv run pytest tests/golden --update-golden   # regenerate golden files (reason in CHANGELOG.md)
uv run python tools/ui_manifest.py --write   # after a deliberate change under ui/
```

Each session works in its own clone or worktree.

## 6. Definition of done

- [ ] Every acceptance criterion met, with how each was verified.
- [ ] `make check` passes, and CI's `check` is green on the pushed branch.
- [ ] New core logic has unit tests; randomness has a seeded test; invariants have Hypothesis properties; any new extension point is exercised by all three fixture consumers (`tests/consumers/`).
- [ ] Golden snapshots unchanged, or regenerated with the reason in `CHANGELOG.md` and a minor (0.x) version bump.
- [ ] `tests/determinism/` unchanged. Never re-recorded.
- [ ] Decisions the plan and ADRs did not cover are written down (a new ADR).
- [ ] `docs/adoption.md` says what each game changes for the release.
- [ ] Final message: summary, files touched, how each criterion was verified, follow-ups.

### Releasing

A release is a commit on a branch whose `check` is green, carrying the trailer `Release-Tag: vX.Y.Z` (matching `pyproject.toml` and `simcore.__version__`) with its CHANGELOG section written. CI's `release` job creates the annotated tag after the checks pass (cloud sessions cannot push tags). Never move or delete a tag. Consumers pin tags only.

## 7. Conventions

- Python 3.12, full type hints, `mypy --strict` for `simcore`. Models are `@dataclass(frozen=True, slots=True)`; return new objects; tuples sorted by id.
- Turns are `int`; turn 0 is each game's start month, passed to `simcore.kernel.calendar`; turns may be negative (TST ADR-0024).
- Attributes are floats in [1.0, 20.0]; clamp on every write (`clamp_attr`).
- No `print` in library code; `logging.getLogger(__name__)`.
- Errors subclass `simcore.kernel.errors.SimError` with a stable `code`.

## 8. Never

- Never re-record `tests/determinism/`, renumber a stream id, or change the derivation.
- Never expose a hidden value through a view, an API helper or a prompt.
- Never call the Anthropic API in tests; use `MockLLMAdapter`.
- Never commit secrets, and never commit under Reece's identity: commit as `Claude <noreply@anthropic.com>`.
- Never weaken a test to make it pass. Never write to a game's repository from a sim-core session.

## 9. When unsure

Ask one short, specific question with your proposed default. Engineering details you may decide and note in your summary.
