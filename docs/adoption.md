# Adopting sim-core

What each game changes to run on a release. Measured against TST `main` `3da2f5b` and PT `main` `0329497`. Plan steps: PT adopts in **SC-2** (as "PT-M19a", alone, after PT-M18 merges and before PT-M19's code); TST in **SC-3** (its M56 slot, after M57 closes v6). Both must leave their golden snapshots and state caches **unchanged** (plan decision 8): any move that cannot is cut to the next release.

## Both games

1. **Depend on a tag.** `simcore[db,llm] @ git+https://github.com/Reece77/sim-core@vX.Y.Z` in `backend/pyproject.toml`, locked in `uv.lock`. sim-core is a **public** repository, so `uv sync` fetches it with no credential: no token, Actions secret or git credential is needed in CI or in cloud sessions (corrected in 0.4; plan decision 3's token was for a private repository). The GitHub name is `Sim-core`; either spelling resolves. Add a test that fails on a non-tag pin.
2. **Streams.** Drop the core rows from `STREAM_IDS` and build the table at start-up with `StreamTable.build(own_rows, aliases=...)`; construct `RngFactory(seed, TABLE)`. Recorded in `tests/determinism/game_streams.json`: TST's 54 own rows (with `aliases={"board": "governance"}` and `legacy_reserved=True`) and PT's 59 (with `aliases={"partnership": "governance"}`) register cleanly and draw exactly as today. Neither table needs a renumbering. TST and PT draw the same for `retire` 12, which PT does not use yet.
3. **Money and deterministic maths:** import `simcore.kernel.money` and `simcore.kernel.dmath` instead of the games' copies (byte-identical apart from the errors import). Delete the copies (a "no shadow copies" test, plan guard 15).
4. **Errors:** game errors subclass `simcore.kernel.errors.SimError` (or the matching generic one: `NotFoundError`, `InvalidDataError`, ...); the API's code mapping is unchanged because the `code` strings are the same.
5. **Ledger** (SC-0004):
   - `LedgerEntry.company_id`/`firm_id` becomes `entity_id`; an entry names its `book` (the default book is `""`).
   - Reporting dimensions move into `LedgerLine.dims`: TST's `division_id`, PT's `practice` and `office_id`. Mappers write them to the same columns as today.
   - Balances are keyed `(entity, account, currency)`. A single-currency game adds `"USD"` in its mapper; account balances do not change.
   - Each game declares a `Chart`. The personal book (`9`) is a book; PT's client-money book (`C`, today `ClientBookEntry` beside the ledger) becomes a book, and its transfer to the firm for a paid bill a `BookBridge`.
6. **State and turn** (SC-0003, SC-0005): `GameState` becomes a `CoreState` with registered sub-states; `turn.py`'s `PHASES` tuple becomes registrations into the twelve slots. The acceptance test is the registered order reproducing today's tuple exactly (as `tests/consumers/{pt,tst}_like.py` show) and the golden snapshots and state cache unchanged. Fields of `TurnContext` that phases pass to each other (PT's `work`, `unserved`, `hiring_hook`, the rival moves) become `scratch` keys or stay on a game subclass of the context; `TurnResult`'s extra outputs (PT's client and personal books, TST's many) become scratch values the game's persist step reads.
7. **Snapshots:** `CompanySnapshot`/`FirmSnapshot` fields become `KpiProvider`s; the persisted `turn_snapshot` row keeps its columns (the provider names the same KPIs).
8. **Log items:** `LogItem.company_id`/`firm_id` becomes `entity_id`; `link_kind` is a `str` the game checks against its own `LinkKind` literal.
9. **Calendar:** TST calls `turn_to_ym(turn)` with no start, which keeps meaning January 2010 (the default). PT's engine code passes the save's `start` at every call site, but PT's own default start is January 2005, pinned by its `tests/unit/test_calendar.py`, while sim-core's default is January 2010: PT keeps its 2005 default in `ptk/sim/dates.py` (thin wrappers over sim-core's functions, PT-M19a decision 4) and must not drop it (corrected in 0.4). Plaza passes its `start_ym` everywhere (its test fails on a call without it). TST keeps its `START_YEARS` check and `from_2010` series helper (game data rules).
10. **Hidden values** (SC-0008): mark hidden fields with `hidden_field()` (potential, hidden traits, true grades, a case's true odds, a rival's true values); make API response models and prompt inputs views; build prompts with `PublicFacts`. This changes no draw.
11. **Guards:** replace the games' purity, call-site and money-guard tests with calls into `simcore_testing` (their own roots and banned packages), and the golden `--update-golden` option with `simcore_testing.plugin`. The games keep their own golden scripts and snapshot files.
12. **Persistence and LLM:** take `simcore_db` (pass the game's suffix, sync variable and migrations folder) and `simcore_llm` (pass the story text kinds and the mock's text hooks) instead of local copies. Each keeps its own tables, mappers, Alembic chain, inbox queries and history pruning.

## Partner Track (SC-2)

- **Re-copying ends.** The six stale AS IS files of plan finding 3 (`llm/base.py`, `llm/anthropic_adapter.py`, `llm/offline.py`, `llm/settings.py`, `config.py`, `db/backup.py`) are replaced by `simcore_llm` and `simcore_db` (TST's newest), not re-copied. `VENDORED.md` shrinks to the UI files and the TST modules v3 still ports; `tools/check_vendored.py` checks `frontend/src/core/` against sim-core's `ui/MANIFEST.json`.
- **RNG:** PT's `RngFactory` refused negative turns and keys; sim-core accepts them (TST ADR-0024). Every draw PT makes today is unchanged; PT keeps refusing negative turns at its own boundary if it wants to.
- **Cases and votes:** checked against PT's code.
  - *Vote noise matches; weights do not:* PT's noise is `rng.stream(turn, "vote", vote_id, person_id).normal(0.0, sd)`, exactly `simcore.governance.ballot_noise` with `stream="vote"`, and its pass rule is the same comparison (`yes * 10000 >= threshold * (yes + no)`). But PT weighs ballots by `points: float` (lockstep points) where `Body` takes integer weights, so a fractional point total could tally differently. SC-2 either shows PT's points are always whole (then `int(points)` reproduces every vote) or widens `Member.weight` to exact rationals (a 0.2 interface change).
  - *Cases do not, yet:* PT's risk cases draw floats (`gen.random()`, `gen.normal(...)`) for stage lengths, drops, offers and outcomes, in its own order (`risk_case`: drop, offer, stage length, trial), while 0.1's machinery draws integers in a fixed order. SC-2 therefore adds a per-kind draw policy to `CaseKind` (stage length, outcome and range placement supplied by the game, with 0.1's draws as the default): an interface addition, so part of the 0.2 minor. If PT's three kinds cannot reproduce their draws through it, they wait for 0.3 under the plan's cut line; Plaza uses the default draws either way.
- **The SC-2 lift** (people, hiring, org with seats, authority and pitches, the actions and automation frameworks, events, founder, family) is not in 0.1; it is SC-2's work behind the 0.1 interfaces, released as 0.2. The plan's cut line (automation, founder and family to 0.3) still applies.
- **UI:** PT's `lib/format.ts` adds `formatHours` and `formatBpShort`; its `lib/attr.ts` takes `{lo, hi}` ranges and adds a strain band; `AttributeRange.tsx` follows. Either sim-core 0.2 takes PT's additions (`formatHours`, `formatBpShort`, a strain band) and settles one range shape, or PT keeps these three as ported files. `slug.ts`, `MoraleBar.tsx`, `ScreenState.tsx` and `ScreenErrorBoundary.tsx` are new to PT.
- **PT-M19:** the multi-currency ledger is built on SC-0004's currency dimension and `translate`, as a sim-core minor release made in PT-M19's lane.

## Tech Startup Tycoon (SC-3)

- **Only the kernel and registries** (plan decision 6): rng with the table above, money, dmath, ledger with its 1-book-plus-personal chart and `division_id` in `dims`, `simcore_db`, `simcore_llm`, the 225 state fields registered as sub-states in groups, and the 92 phase imports registered in the twelve slots. TST's own people, org, automation, events, founder and family stay TST's (SC-4 is deferred).
- **Golden snapshots and M30's state cache unchanged** is the exit test. The state digest TST's cache uses is TST's own; registering sub-states must not change what it hashes.
- **Ids 4, 5, 15, 16 and 18** stay TST's through `legacy_reserved=True`; no other game may use them.
- **Turn time:** the registries add one mapping lookup per sub-state access and one indirection per phase; TST's timing budgets (`make check-timing`) must hold.
- **No TST file changes in SC-1.** This report is for the TST session Reece authorises for SC-3.

## Plaza (PL-M0)

- Start on sim-core 0.2 (or 0.1 for the kernel, books, cases and governance if PL-M0 runs before SC-2 finishes). Register Plaza's streams from 20, avoiding 200-299. `tests/consumers/plaza_like.py` is a worked example of heat, territory, the dirty/clean books with a leaky bridge, investigations and the council; Plaza's real providers replace it, and its first territory milestone (PL-M3a) is the gate for freezing the interfaces at 1.0.

## 0.2 (SC-2b, PT-M19b; SC-0012)

What 0.2 adds, what each game changes to take it, and what is cut to 0.3. No consumer's results move.

### Partner Track (PT-M19b)

1. **Pin `v0.2.0`.** Delete the lifted copies: `ptk/sim/people/` (except the founding-partner build, kept as `ptk/sim/founding.py`), `ptk/sim/fastcopy.py`, `hiring/models.py` and the offer, morale and resignation formulas, `org/models.py` and `org/formulas.py`, and the dispatcher of `actions/__init__.py`. What stays PT's is renamed so no PT path shadows a sim-core package: `hiring/` → `recruitment/`, `org/` → `firmorg/` (the `org.actions` module-name check keeps matching), `actions/` → `player_actions.py`.
2. **Renamed fields** (values and field order unchanged): `Employment.firm_id`, `Search`/`Candidate`/`Offer.firm_id`, `OrgUnit`/`HiringPlan.firm_id` → `entity_id`; `RevealState.observer_firm_id` → `observer_id`; `Person.school_tier` → `tier`, `bar_admissions` → `admissions`, `founding_partner` → `founding_member`; `WorkMonth.practice_tenths` → `area_tenths`; `Search.school_tiers` → `tiers`; `OrgUnit.practice` → `area`; `OrgState.firm_units`/`firm_plans` → `entity_units`/`entity_plans`; `HiringPlan.campus` → `channel == "campus"`. Mappers write the same columns; the API's field names do not change.
3. **PT's rules behind the general code:** `ptk/sim/staff.py` (`new_person`: a lawyer's school tier first, admissions past trainee, partners' portability, the `us` name pool; `starting_strain` on PT's `strain` stream; `people_phase` with PT-M6's modifiers as the strain factor); `GameData.area_keys` (the practices) and `familiarity_main_draws`; `ResignBalance.lateral_market_pull`. `player_actions.py` registers each system's kinds with sim-core's `ActionRegistry` (hiring as the fallback, as before).
4. **The state digest:** `ptk.balance.state_cache.LIFTED` maps each lifted class, and each PT state class whose package was renamed (the seat models), to its recorded name (Reece, 2026-11-28), so `state_hashes.json` is unchanged.
5. **UI:** copy `ui/` to `frontend/src/core/` and pin its manifest; delete `lib/format.ts`, `lib/attr.ts` and `components/AttributeRange.tsx` and import `src/core/`.

### Plaza

- Upgrade as its own sub-task. `ui/lib/attr.ts` ranges become `{lo, hi}` and `byStrength` takes ranges with a label (no Plaza file uses either at PL-M0's close; check before copying).
- Use `simcore.people` for its members: its levels, areas (territories) and roles are data; pass its tier and portability rules and its starting-strain stream (from Plaza's own rows). `simcore.hiring`'s and `simcore.org`'s models and formulas and `simcore.actions.ActionRegistry` are ready; Plaza writes its own recruiting, org and event phases until 0.3.
- `CaseKind.draws`: the default (`IntegerDraws`) is 0.1's; nothing moves.

### Tech Startup Tycoon (SC-3)

- Nothing changes: SC-3 takes the kernel and registries only. TST's own people, hiring, org and actions stay TST's (SC-4 is deferred).

### Cut to 0.3

| Move | Why it waits |
| --- | --- |
| Hiring's phases and actions (searches, campus, payroll, morale and departures, tag reveals, the delegate hook) | Ten PT domain imports (pay scales, offices, the macro's lateral market, pro bono, rankings, reputation) and the whole game state: needs a recruiting-context provider |
| Org's phases, rules, delegates, reports and actions; seats, authority, pitches | Sixteen domain imports; law-shaped seat data |
| The events framework (director, triggers, effects, templates, render, colleagues, text kinds; PT's event service and validator) | Its records carry a client, a matter and a practice in digest order; law's triggers and effects: needs a subject/target design |
| `automation/`, `founder/`, `family/` | The plan's cut line |
| PT's risk cases on `Case`, its votes on `Body` | Their records carry more than `Case`/`Motion` and are in PT's digest; claimants' drops and offers are monthly events the machinery does not run. The draw policy (`UniformSlots`, shown to reproduce PT's stage and outcome draws) and exact weights are in 0.2 |
| PT-M19a's cuts 3-5 (`GameState` as a `CoreState`, `LogItem.entity_id`, the inbox's render half) | The first changes the root's digest structure; the others were not attempted. Cuts 1-2 go to PT-M19 (its brief) |

## 0.3 (PT-M19; SC-0013)

What 0.3 adds and what each game changes to take it. No consumer's results move.

### Partner Track (PT-M19)

1. **Pin `v0.3.0`.** Take sim-core's `LedgerEntry` and `LedgerLine` (PT-M19a's cut 1): `firm_id` becomes `entity_id`; the practice and office become `dims` (`("office_id", n)`, `("practice", key)`); PT's firm entries stay in the default book, checked against PT's `Chart`.
2. **Balances keyed by currency** (PT-M19a's cut 2): `(firm, account, currency)`. The `ledger_line` table gains a `currency` column (a migration); a US-only firm's balances are all `USD`, unchanged in value.
3. **Offices' books in their own currency:** PT's jurisdictions name a currency; `simcore.kernel.currency` converts an office's lines at the month's average rate and consolidates the firm to US dollars each month with a translation reserve (ADR PT-0021). The golden snapshots and state cache are re-recorded once, with the reason in PT's CHANGELOG.

### Plaza and Tech Startup Tycoon

- Nothing changes. A single-currency game need not import `simcore.kernel.currency`.

## 1.1 (SC-0023: conversations)

Additive. A game that pins 1.1.0 and does not import `simcore.talks` sees no change.

- **Partner Track (PT-M28):**
  - pin `v1.1.0`;
  - build its six conversation kinds as `TalkKind`s (and merger talks as a `MeetingKind`) in its `balance.yaml`;
  - open them on its own streams (`talk_open` 340, `talk_delegate` 341, `talk_meeting` 342);
  - apply an `Outcome` only through `bounds.checked`;
  - carry `TalkView` or `MeetingView` to its API and prompts.

  Its golden snapshots and state cache stay unchanged until a conversation is held.
- **Tech Startup Tycoon:** nothing to do. Adopting `simcore.talks` in place of `tst/sim/talks/` and `tst/sim/meetings/` is a TST session's work:
  - its tables become `TalkKind`s and `MeetingKind`s;
  - its tone, persona, credibility and commitments stay its own;
  - its stream `talks` (72) keeps its call site.

  Adopting it freezes the package (SC-0023 decision 5).
- **Plaza:** nothing to do.

## 1.0 (SC-0022: the interface freeze)

- **All games:** pin `v1.0.0` from any 0.5-0.7 pin, and nothing changes. Every 1.0 change is additive, a typing widening or a guard that flags fewer lines, and no result moves. The downstream jobs ran each game's `main` of 2026-12-11 with 1.0.0 installed (CHANGELOG). From 1.0, sim-core keeps SC-0022's promise:
  - every name you import from a frozen module stays, with a compatible signature, until 2.0;
  - no protocol you implement gains a member;
  - no record you hold in your state gains a field;
  - no default-path result moves.

  `simcore.markets` and `simcore.interfaces.Hooks` are experimental and may change in a minor.
- **Rules now written down:**
  - effects move no money and write no log, so the caller posts and reports beside them;
  - a KPI is a number, so a band is its index;
  - give `run_areas` a stream of its own;
  - motion ids are the game's;
  - one bridge per leakage rate.
- **Plaza** (optional, results unchanged):
  - `Effect.of(...).with_source("raid:<id>")` names a cause for Explain;
  - `require_param(effect, "delta_bp", int)` in place of `_int_param` and `_str_param`;
  - `registry.check(effect)` gives the clamped effect and the names of the clamped params, in place of validating twice in the conflict phase;
  - `RivalHolding` may be a frozen dataclass (`AreaRule.key` is read-only).

  Plaza's own guards are unchanged: the money guard flags no more lines than before.
- **Partner Track:**
  - nothing to change;
  - `gather_work` and `EffectRegistry.apply` take its `GameState` root without a cast if it adopts them, while `run_areas` and its context stay typed on `CoreState`;
  - `TurnContext` stays typed on `CoreState` (SC-0022 decision 7.7), so PT's phase casts stay;
  - `simcore.markets` is experimental: PT is its one caller, and its clamp order is a candidate for a minor (as an opt-in, since a default change would move PT's results).
- **Tech Startup Tycoon:**
  - nothing to change;
  - its money guard's own fix for protocol float properties (M67r-A decision 21) is now sim-core's (`declared_float_methods`), and can be dropped in favour of `scan` when convenient;
  - `field(metadata=HIDDEN)` and `hidden_field()` are the same marker; on 1.0, `hidden_field()` type-checks as a field specifier (it has since 0.4).

## 0.7 (SC-0021: share markets)

- **All games:** upgrading changes nothing. `simcore.markets` is new and nothing existing changed.
- **Partner Track** (PT-M24): pin `v0.7.0` and build outside capital on `simcore.markets`:
  - the listing's price and offering;
  - private equity and placings at `DealBalance`'s prices;
  - a take-private at `take_private_premium`;
  - dividends with `split_by_shares`.

  PT's fundamentals are its last twelve months' fees, their growth and its margin. Each call site draws on a PT stream (ADR PT-0012).
- **Tech Startup Tycoon:** nothing to change at its v0.3.0 pin. When it adopts 0.7, it may import `simcore.markets.formulas` and `config` in place of `markets_public`'s own (the unit tests pin them to TST's values, so its results do not move) and delete its copies. Its no-copy guard then lists them through `LIFTED`.
- **Plaza:** nothing to change.

## 0.6 (SC-0020: platform-exact draws)

- **All games:** upgrading changes nothing: the default `RngFactory` hands out numpy's `Generator`, and the derivation is unchanged. To opt in, construct `RngFactory(seed, TABLE, exact=True)`; a game that overrides `stream` (TST) wraps its `PCG64` with `self.generator_type(...)` instead of `np.random.Generator(...)`. Every `standard_normal`, `normal` and `poisson` draw is then platform-exact, and results move only at draws where the platform's C library was not correctly rounded. Re-record golden snapshots and state caches once, with this release as the reason, and turn on `simcore_testing.draw_guard.check_draws` over the sim package (allow reviewed lines with `allowed=`): it bans numpy's other distributions, which still call the C library, and generators built outside the factory.
- **TST** (M67r-A's resumption): jump the pin from v0.3.0 to v0.6.0 (0.4 and 0.5 move none of its results; the downstream job runs its `main` on each); `exact=True` and `generator_type` in `tst/sim/rng.py` (the two edits of `tools/probe/tst_exact.py` at 0.6.0); its M35a guard extended with `check_draws`, which its sim package already passes. The probe's moves: none of the ten golden seeds, one of M30's nine runs (`full_integrator/2`, from turn 97). Optional and separate: delete `money_ext`'s `times_over`/`ceil_div` and its own guards in favour of 0.5's.
- **Partner Track:** nothing to change. Before opting in it needs an exact `beta` for `risk/claims.py`'s two draws (the guard bans `beta`). The automation, founder and family lift is not in 0.6 (SC-0020): PT keeps its packages.
- **Plaza:** nothing to change; it calls only `normal`, `random` and `integers`, so it can opt in whenever it chooses.

## 0.5 (SC-0019: the games' reports; Sim-core#2)

Nothing is required: every change is additive or opt-in, and each game's golden snapshots and state cache pass unchanged on 0.5.0 as its `main` stands (CHANGELOG, "Downstream"). Pin `v0.5.0` to take what follows. Interfaces stay changeable until 1.0, which now follows Plaza's PL-M7 (Reece, 2026-12-03).

### Plaza

- **Desertion:** `TEXT = HiringText(..., resign_reason="deserted")`; `_desertions` and `CORE_RESIGNED` in `plaza/sim/recruitment.py` can go. Results are unchanged: the core writes "deserted" where Plaza renamed "resigned" in the same turn.
- **Energy:** `energy_per_month` is already 0, so `starting_pay` no longer creates the leader's energy record; the strip in `start_recruitment` becomes a no-op and can go.
- **The sponsor in `check_search`:** `request.actor_id` is the acting member; a sponsor check written outside `check_search` can move into it.
- **Never-hired recruits:** call `phases.retire_unhired(h, after_months=N)` in the people phase (after `expire_candidates`), with `N` in `balance.yaml`, and drop Plaza's own rows of the returned ids (`search_regions` holds searches, not people, so likely none). This moves Plaza's results (fewer people in the state and the digest): a decision for a Plaza milestone, with golden snapshots and the state cache regenerated and the reason in its CHANGELOG.
- **Hours:** Plaza's members' hours are area hours since PL-M3a, so the default is right. A context that wants every hour to count implements `worked_tenths(work)` (`WorkedHoursRule`).
- **Areas (PL-M17):** an `AreaRule` may read the game's data from `ctx.data`, passed as `run_areas(..., data=...)`, or keep it in its constructor.

### Partner Track

- Nothing changes. PT's contexts keep "resigned", track energy and count area hours, so every default is PT's own behaviour. `retire_unhired` is available if PT wants to prune its lateral and campus pools; calling it moves PT's results.

### Tech Startup Tycoon (Sim-core#2)

- `money_ext`'s `times_over` and `ceil_div` become imports from `simcore.kernel.money`; TST's no-copy check (`test_the_thin_module_holds_only_what_sim_core_lacks`) then holds with nothing left in the thin module.
- The migrator: `Migrator.ensure_current` raises `simcore.kernel.errors.SaveTooNewError` for a save from a newer build; TST's patch goes, and its API maps the same `save_too_new` code.
- The purity test: `scan_package(TST_SIM, banned, allowed=("threading",))`.
- The money guard: `scan(TST_SIM, aliases=WIDE_ALIASES)` matches TST's M57r-A guard (`times_over` and `round_half_even` are exact by default).

### Cut to 0.6

| Move | Why it waits |
| --- | --- |
| `automation/`, `founder/`, `family/` | A lift of about 6,500 lines needs a local PT adoption showing PT's results unchanged; no consumer needs them before Plaza's v2 (SC-0019 decision 11) |
| PT's risk cases on `Case`, its votes on `Body`; core action dataclasses and dispatchers; `TurnContext` generic over the root | As in 0.4's cut |
| Plaza's other PL-M1b points: a stream for a lateral recruit's starting strain; `people_month` reading `judgment_of_talent` by name | Not in 0.5's brief |

## 0.4.1 (the three-consumer downstream gate)

No game needs to change anything: 0.4.1 changes no library code, so its results equal 0.4.0's. Taking it is optional (pin `v0.4.1` where a game would pin `v0.4.0`).

- **Every game:** sim-core's CI now runs your golden snapshots, state cache and determinism tests at a fixed `main` commit against each candidate (PT `3a12483`, TST `6c80f56`, Plaza `06a8f65`). Your no-copy adoption guard is not run there (SC-0018); keep enforcing it at your own pin. A sim-core release that would move one of your results fails its own CI before it is tagged.
- **Tech Startup Tycoon:** on 0.4.0 and 0.4.1, as `main` stands at `6c80f56` (pinning v0.3.0), golden snapshots, M30's nine 360-month runs, the stream corpus and M56's core tests pass unchanged. `money_ext` stays until 0.5.0 ships Sim-core#2.
- **Plaza:** on 0.4.1, as `main` stands at `06a8f65` (pinning v0.3.0), golden snapshots, the state cache and the stream tests pass unchanged.

## 0.4 (SC-2c; SC-0014 to SC-0018)

What 0.4 adds and what each game changes to take it. No consumer's results move: PT's golden snapshots and `state_hashes.json` pass unchanged on 0.4 as PT stands, and with all four moves below applied together in a local PT tree (PT `main` `3a12483`; golden, nine state-cache runs, unit, property and integration suites).

### Partner Track

Pin `v0.4.0`. Each move is independent; the order below is the one the local adoption used.

1. **Fixes (no PT change needed to keep results):**
   - Hidden fields without a default may use `hidden_field()` again (`ptk/sim/matters/models.py`, `ptk/sim/risk/models.py`); add `simcore.kernel.hidden.hidden_field` to ruff's `flake8-bugbear.extend-immutable-calls`.
   - Keep `ptk/sim/dates.py` and its January 2005 default (step 9 above, corrected).
2. **PT-M19a's cuts 3-5 (SC-0016):**
   - `GameState(RootState)` with `__substates__ = SUB_STATES` and `check_root(GameState)` at import. Nothing else changes: the class, its fields and their order are PT's, so the digest does not move. `FirmSnapshot`'s KPIs may become `KpiProvider`s typed on `GameState`.
   - `ptk/sim/log.py` keeps `LinkKind` and re-exports sim-core's `LogItem`, `ParamValue` and `inbox_item`; `LogItem(firm_id=...)` and `item.firm_id` become `entity_id` (four sites: `firmorg/delegates.py`, `balance/game.py` twice, `db/state_io.py`, which still writes the `firm_id` column).
   - `ptk/db/inbox.py`: `render` delegates to `simcore_db.inbox.render`, and `inbox_rows` builds `InboxItemRow`s from `render_items(items, player_id, templates)`.
3. **Events (SC-0014):** `ptk/sim/events/` keeps PT's triggers, crises, matter draws, effect handlers, catalog, `TargetScheme` (`firm`, `client`, `matter`, extra `partnership`), templates, text requests and placeholder names, and plugs them into `simcore.events`; a new `content.py` holds ADR PT-0013's subject and effect rules. Renames (values and order unchanged): `GameEvent`, `Storyline`, `QueuedEvent`: `firm_id` → `entity_id`, `client_id` → `party_id`, `matter_id` → `project_id`, `practice` → `area`; `Modifier`, `TextRequest`, `EventRequest`: `firm_id` → `entity_id`; `TextRequest.kind` is a `str`. `LIFTED` gains `simcore.events.models.{ColleaguePair, Effect, EventChoice, EventRequest, EventsState, GameEvent, Modifier, QueuedEvent, Storyline, TextRequest}` → `ptk.sim.events.models.*`. `ptk.sim.errors` re-exports the three event errors. `db/events_io.py` writes the renamed fields to the same columns and JSON keys (no migration). PT's no-copy guard cannot list `events` until the package is renamed (as `org` → `firmorg` in 0.2).
4. **Org, seats, authority and pitches (SC-0017):** `ptk/sim/firmorg/` keeps `practices.py`, `kinds.py`, `seat_phase.py`, each seat's rule bodies, pitch kinds, candidates, execution and measurement, report facts and the action dataclasses, registering into `simcore.org`. Renames: `SeatHolder`, `SeatAuthority`, `SeatDecision`, `Pitch`: `firm_id` → `entity_id` (`Pitch.kind` is a `str`); `FirmLeadership` is `simcore.org.seat_models.EntityLeadership` (PT keeps the alias) with `exco_elected`/`exco_proposed` → `committee_*`; `LeadershipState.firms` → `entities` and `.firm()` → `.entity()`; `OrgView.founder_id` → `root_leader_id`. `LIFTED`'s six seat-model keys move to `simcore.org.seat_models.*` (values unchanged). `db/leadership_io.py` keeps the stored JSON keys (no migration). `interfaces.run_seat_rule` subclasses `HolderMonth`. PT's `HOMONYMS` entry `ptk.sim.firmorg.pitches.Candidate` becomes stale.
5. **Hiring's phases and actions (SC-0015):** `recruitment/phases.py` becomes `PTRecruiting` (scales, offices, overheads, summer pay, COO rent, campus calendar) plus `_cost_lines`; `actions.py` keeps its dataclasses and dispatcher; `hook.py` maps the core's views to PT's; streams `hiring`, `morale`, `resign`, `tags`, `campus`, `people_gen` are passed in. No class in the digest moves. With cut 4, the adapter's `inbox_item(..., link_kind=...)` needs no `type: ignore`. The adapters and copies PT deletes or replaces are listed in step 6.

6. **The no-copy guard and what PT deletes (SC-0018).** sim-core's CI deselects `test_core_adoption.py::test_no_lifted_module_has_a_copy_in_ptk`; PT enforces it at its own pin (PT-M19c), reading `simcore._lifted.lifted_through(simcore.__version__)` instead of scanning whole packages, and adds `events` beside `people`, `hiring`, `org` and `actions`. On PT `main` `3a12483` with 0.4 pinned and nothing adopted, the guard reports 61 names. The local adoption used thin adapters that kept PT's names for its callers; they are a starting point, and each is deleted once its callers call the core directly:
   - `ptk/sim/recruitment/actions.py`: `Outcome`, `open_search`, `close_search`, `check_candidate`, `scout`, `make_offer`, `withdraw_offer`, `set_pay_policy`, `lay_off`, `spend_energy` (about fifteen PT modules import it), `open_candidate`, `judgment` → `simcore.hiring.actions` (keep the action dataclasses and the dispatcher).
   - `ptk/sim/recruitment/phases.py`: `payroll`, `monthly_cost_lines`, `resolve_offers`, `start_signed`, `end_notices`, `expire_candidates`, `lateral_batches`, `morale_and_departures`, `morale_terms`, `monthly_tag_reveals`, `reset_energy`, `apply_scale`, `ask_cents`, `bonus_cents`, `hours_ratio`, `starting_pay`, `CostLine` → `simcore.hiring.phases`/`context`, called with PT's `RecruitingContext` (`PTRecruiting`, which keeps scales, offices, overheads, summer pay, COO rent and the campus calendar) and PT's stream names; callers in `turn.py`, `setup.py` and the API move with them.
   - `ptk/sim/recruitment/rules.py` and `pay.py`: `OfferPreview`, `offer_preview`, `floor_cents`, `offer_pitch`, `policy_pay_cents`, `prorated` → `simcore.hiring.rules`/`phases`/`formulas`.
   - `ptk/sim/state.py`: `with_people`, `with_employment`, `with_reveals`, `with_search`, `with_candidates`, `with_offer`, `with_person_states` → `simcore.hiring.records` (`with_firm` and `with_person` stay PT's).
   - `ptk/sim/interfaces.py`: `SearchView`, `CandidateView`, `HireView` → `simcore.hiring.hook`'s (`firm_id` becomes `entity_id`).
   - `ptk/sim/partnership/laterals.py`: `resolve_offers` and `open_candidate` are PT's own laterals, not copies: rename them or list them in `HOMONYMS`.
   - `ptk/sim/firmorg/`: `rules.OrgView`, `ManagerTerms`, `teammates`; `delegates.activity_text`, `plan_offer_salary`, `still_needed`; `seat_data.AuthorityDef`, `Guardrail`; `seat_models.SeatHolder`, `SeatAuthority`, `SeatDecision`, `Pitch`, `LeadershipState` → `simcore.org.*` (PT keeps `FirmLeadership` as an alias, and its rule bodies, pitch kinds, reports' facts and action dataclasses). The stale `HOMONYMS` entry `ptk.sim.firmorg.pitches.Candidate` goes.
   - `ptk/sim/events/`: the records, director, effects, modifiers, colleagues and render move to `simcore.events`; PT keeps its triggers, handlers, catalog, scheme, templates and `content.py`, and renames the package (as `org` → `firmorg` in 0.2) before listing `events` in the guard.
   No PT file was committed: the local adoption trees were discarded after the runs.

### Plaza

- **Upgrade** as its own sub-task (from v0.3.0 at PL-M1a; PL-M1a's branch passes its 142 tests and mypy on 0.4 unchanged).
- **Books:** every clean account starts with `C`, so `Book("clean", "C")` with `Chart(..., default_book="clean")` makes `check_declared`'s stray-account guard the chart's own (`BookError: no book for ...`).
- **KPIs:** `CashKpis` can be a `LedgerKpiProvider` (`ledger_kpis(state, entity, balances)`) registered with the others, instead of being built inside the snapshot phase.
- **Hidden values:** `hidden_field()` works without a default under mypy (informant risk, true odds).
- **UI:** copy `ui/` again (`toSaveSlug(name)`); `NewGameScreen.tsx` calls it unchanged.
- **Recruiting:** implement `RecruitingContext` (pay, morale, search, intake and books for members) and run `simcore.hiring.phases` with Plaza's own stream names; Plaza writes its own action dataclasses until a core set lands (0.5 follow-up).
- **Events:** build on `simcore.events` from the start: a `TargetScheme` and catalog in Plaza's words (crew, contact, job), and Plaza's content rules (ADR PL-0008) registered as `ContentRules` text and effect rules so every draft and effect passes them.
- **Seats:** the council and lieutenants can use `simcore.org` seats, authority and pitches with Plaza's own seat data.

### Tech Startup Tycoon (SC-3)

- Nothing is required. M56 runs on v0.3.0 and nothing it uses changes. At SC-3, TST's 225-field root can become a `RootState` without being restructured.

### Cut to 0.5

| Move | Why it waits |
| --- | --- |
| `automation/`, `founder/`, `family/` | Reece: Plaza does not need them until its v2 |
| PT's risk cases on `Case`, its votes on `Body` | SC-0012's reasons stand (records carry more than `Case`/`Motion`; float tallies in the digest) |
| Core action dataclasses and dispatchers for hiring and org | Each game's decision-log payloads are its own vocabulary; Plaza needs a core set first |
| `TurnContext` generic over the root | Bare `TurnContext` annotations would break games under `mypy --strict` on 3.12 (SC-0016) |
