# sim-core 0.6.0: platform-exact draws, and the automation, founder and family lift

**Goal:** (A) a generator that draws the same normal and Poisson numbers on Linux, Windows and macOS. Games opt in. A game that doesn't opt in gets 0.5's results to the bit, and so do the determinism corpus and every consumer's snapshots. (B) PT's `automation/`, `founder/` and `family/` lifted into sim-core with PT's results unchanged.

**Release:** 0.6.0, a minor: new interfaces, and results move only for a game that opts in. It bundles two parts (Reece, 2026-12-08): **A**, platform-exact draws, and **B**, the lift SC-0019 decision 11 moved to 0.6. **ADR:** SC-0020, written by this session for both parts. **Requested by:** TST M67r-A, decision 19 (`docs/tasks/M67r-A-review-11-engine-fixes.md` in Reece77/Tech_Executive_Tycoon, branch `m67r-a`), for part A. That milestone stays unmerged until TST adopts this release (Reece, 2026-12-08).

**Order:** build part A first, and run its adoption probe (Verification, part A) before starting part B. TST is blocked on part A, so if part B stalls, stop and ask Reece whether to release A alone.

# Part A: platform-exact draws

## The defect

numpy's `Generator.standard_normal` (and `normal`, which is `loc + scale x` the same draw) is a ziggurat. Its common path uses only the raw 64-bit word, a table look-up and a multiplication, so it is exact on every platform. Two rare paths call the platform's C library:

- **the tail** (|z| > r = 3.6541528853610088; about 3 draws in 10,000), which computes `-log1p(-u) / r` and `-log1p(-u)` from uniforms `u`;
- **the wedges**, whose accept test compares against `exp(-x*x/2)`.

MSVC and glibc round `log1p` and `exp` differently on some inputs. A quick measurement on 300,000 dyadic uniforms found glibc's `log1p` was not correctly rounded on 21,699 (7.2%) and its `exp` on 256 (0.09%). A tail draw on such an input differs between platforms in its last bit. A wedge draw can in principle flip its accept test, which then changes every later draw on that generator, though for that a uniform has to land within one ulp of the boundary.

**Seen in TST** on M67r-A's branch (determinism run 48008594670, `full_integrator` seed 2): one generated person's skill was 12.828603174169382 on Linux and 12.82860317416938 on Windows, after a tail draw of 3.7668 in `generate_person`. `main` passes TST's ten determinism runs only because none of their tail draws hits a disagreeing input.

**Poisson** has the same defect: for a mean below 10 numpy multiplies uniforms against `exp(-lam)`, and from 10 (PTRS) it uses `log`, `exp` and its own log-gamma, all from the C library. TST draws Poisson at four sites; M57r-A's `poisson/42` determinism probe has so far found no difference.

## Decisions for part A (from the request; record them in SC-0020)

1. **Opt-in, never a default.** `RngFactory(seed, table, exact=False)`. With `exact=True`, `stream()` returns `ExactGenerator`, a subclass of `numpy.random.Generator` on the same `PCG64` and the same derivation (SC-0002 never changes). It overrides `standard_normal`, `normal` and `poisson`. `derive()` and every other method are untouched, so `tests/determinism/` stays as recorded and is never re-recorded.
2. **Draw-compatible with numpy.** `ExactGenerator` replays numpy 2.x's algorithms on the same raw words (`bit_generator.random_raw()`; numpy's `next_double` is `(raw >> 11) x 2^-53`), consuming exactly the words numpy would. The C library is replaced by correctly rounded `dmath` functions. On the common path its result equals numpy's to the bit. It differs only where the platform's `log1p`, `exp` or log-gamma is not correctly rounded, so a game that opts in moves only at those rare draws. Read the ziggurat in numpy's `numpy/random/src/distributions/distributions.c` (`random_standard_normal`) and the Poisson in `random_poisson`, at the numpy version consumers lock (2.5.4 in TST). Take the 256-entry tables `ki_double`, `wi_double` and `fi_double` from `ziggurat_constants.h`, with numpy's BSD-3 notice, or regenerate them and assert they are equal.
3. **`dmath` gains `log1p` and `lgamma`**, correctly rounded through `decimal` like its other functions. For `log1p(-u)` with a dyadic `u`, `1 - u` is exact in `decimal`. Record them under a new corpus key (`dmath_exact`); the existing `dmath` digest never changes.
4. **Exact by construction on every path**: tail, wedge and both Poisson regimes. Don't settle for "rare enough": the wedge test uses `dmath.exp`.
5. **Fast enough.** Measure `ExactGenerator` against numpy for scalar draws and `size=n` arrays. If a pure-Python replay of every draw is too slow for TST's turn budget (`make check-timing`; 1,000 ms a month on a 2039 save, runner-adjusted), keep numpy for each draw and replay only when needed. Save the bit generator's state, draw with numpy, and if any result has |z| > r, restore the state and replay that call. A wedge draw can't be detected from outside, so this choice must be argued in SC-0020 with the measured odds, or the full replay kept. Record the timings.
6. **The guard ships too.** `simcore_testing` gains a check that flags, in a game's sim package, any call of a libm-backed `Generator` method other than the overridden ones (`exponential`, `standard_exponential`, `gamma`, `standard_gamma`, `beta`, `lognormal`, `standard_t`, `chisquare`, `vonmises`, `multivariate_normal` and the rest), and any `Generator` built outside an `RngFactory`. A game turns it on when it opts in. Audit the methods TST, PT and Plaza call (TST: `normal`, `standard_normal`, `poisson`, `random`, `uniform`, `integers`, `choice`, `permutation`, `shuffle`); add any other libm-backed one a consumer uses to `ExactGenerator`, or list it as banned.
7. **Core machinery keeps drawing on the generator it is given.** `people.generator`, `people.growth`, `hiring.phases`, `governance` and `interfaces` call `gen.normal` on the generator the caller's factory made, so they are exact exactly when the game opted in. No core call site changes.

## Verification (part A)

- **Compatibility:** over at least 10^7 standard normals and 10^6 Poisson draws, across seeds and the means consumers use (small, around 10 and large), `ExactGenerator` equals numpy on Linux everywhere except draws where the C library's `log1p`, `exp` or log-gamma is not correctly rounded on that draw's inputs; the test computes that set independently and asserts equality off it. The generator's state after each call equals numpy's, so the same words were consumed.
- **Platform-exact:** a new `tests/determinism/exact_corpus.json` hashes `ExactGenerator` draws (tail-heavy: seeds and keys chosen so the corpus holds at least 1,000 tail draws and 1,000 wedge rejections, recorded once and never re-recorded). A new Windows job in `check.yml` (and macOS if cheap) checks it and the existing corpus. Linux and Windows must give the same bits.
- **Unchanged without opting in:** the existing corpus, `game_streams.json` and every downstream consumer at its `main` (golden snapshots, state caches, determinism), exactly as SC-0018 gates 0.5.
- **Adoption probe:** in a local TST tree on `m67r-a`, set `exact=True` in `tst/sim/rng.py`. TST's `determinism` workflow (Linux and Windows, 120 months, ten runs) must then pass `compare`, including `full_integrator/2`. Report how many of TST's golden seeds and M30 runs move, and from which month.
- Hypothesis properties: `normal(loc, scale)` is `loc + scale * standard_normal()` on the same words; `size=n` equals n scalar draws; Poisson is a non-negative integer.

# Part B: the automation, founder and family lift (SC-0019 decision 11)

## What moves

PT's `automation/`, `founder/` and `family/` packages, about 6,500 lines, move into `simcore` behind game-supplied contexts, as 0.4 lifted hiring and org (SC-0015, SC-0017). The plan's rule of two holds for them by the plan's own naming (SC-0019 decision 11 scheduled them). Plaza's v2 is the first new caller; TST keeps its own versions (plan section 1: only 0.08 to 0.12 of the lines are shared), so TST changes nothing for part B.

## Decisions for part B (record them in SC-0020)

1. **Proof by adoption, as 0.2 and 0.4 did:** the lift is shown not to move results by adopting it in a local PT tree. PT's golden snapshots and all nine state-cache runs must be unchanged, and so must `test_core_adoption.py` and `test_core_cases.py`. Anything that cannot be lifted without moving PT's results is cut to 0.7, and SC-0020 lists it.
2. **No game nouns in `simcore/`** (`tests/unit/test_no_game_nouns.py`): a firm's founder is an entity's founder, and so on. PT's names become PT's aliases or wrappers.
3. **No protocol gains a required member** that 0.5's consumers lack (SC-0019 decision 1). New contexts are new protocols. Every widening of an existing one has a default that keeps 0.5's behaviour.
4. **Draws:** the lifted code draws only on core names or streams its caller passes in (SC-0002 decision 7). Any new core stream takes an id in 200-299, and the call-site guard covers it. The lifted code's `normal`, `standard_normal` and `poisson` calls go through whatever generator the caller passes, so part A makes them exact for a game that opts in.
5. **Publish what was lifted:** `LIFTED` gains `("0.6.0", (...))` with every lifted module (SC-0018 decision 3). Each new extension point is exercised by all three fixture consumers in `tests/consumers/`.

## Verification (part B)

- PT at its `main` with the lift adopted locally: golden snapshots, nine state-cache runs, determinism and the core-adoption tests unchanged. Record the PT commit and the adoption diff's size in SC-0020; PT's own adoption milestone (PT-M19f or as PT names it) makes that change on PT's side.
- The `downstream` job, unchanged: PT, TST and Plaza at their `main` with 0.6.0 installed, results unchanged (PT's no-copy guard family deselected as SC-0019 decision 12 explains, re-enabled by PT at its new pin).

## Out of scope

- Changing the derivation, any stream id, or the default generator.
- Any game's adoption. Each game opts in in its own milestone: TST in M67r-A's resumption (pin v0.3.0 to v0.6.0, `exact=True`, its M35a guard extended with sim-core's, every fixture re-recorded once), and PT and Plaza when they choose.

## Adoption notes (`docs/adoption.md`)

- **All games:** upgrading changes nothing. `RngFactory(..., exact=True)` makes every normal and Poisson draw platform-exact, moving results only at draws where the C library was not correctly rounded. Re-record golden snapshots and state caches once, with this release as the reason, and turn on sim-core's draw guard.
- **PT (part B):** delete its `automation/`, `founder/` and `family/` in favour of sim-core's, keeping its golden snapshots and state cache unchanged, in its own adoption milestone. Plaza takes them when its v2 needs them.
- **TST:** jumps from 0.3.0. 0.4 and 0.5 don't move its results (the downstream job runs TST's `main` on each), so the only move is the opt-in. It can also delete `money_ext`'s `times_over`/`ceil_div` and its own guards in favour of 0.5's (SC-0019 consequences); that is optional and separate.

## Definition of done

sim-core's CLAUDE.md §6, plus: SC-0020 written for both parts; the lift listed in `LIFTED` and adopted locally in PT with its results unchanged; `tests/determinism/` unchanged apart from the new `exact_corpus.json` and the `dmath_exact` key; the Windows job green; CHANGELOG 0.6.0 says no consumer moves unless it opts in, with the adoption probe's TST numbers; the release commit carries `Release-Tag: v0.6.0`.
