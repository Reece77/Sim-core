# sim-core

The shared, pure simulation kernel of Tech Startup Tycoon, Partner Track and Plaza.

```text
simcore           pure: seeded streams, integer-cent multi-book ledger, calendar, deterministic
                  maths, composable state, the turn's phase registry, interfaces, data registry,
                  case machinery, governing bodies, hidden-value views; from 0.2 people,
                  hiring and org models and formulas, and the action registry
simcore_db        SQLite per save, one transaction per turn, Alembic per game, backups
simcore_llm       LLM adapters (Claude, template, mock), settings and meter, prompt allowlist
simcore_testing   guard suites games reuse: purity, stream call sites, money guard, golden files
ui/               the vendored UI shell, hash-checked by MANIFEST.json
```

A game depends on a tag:

```toml
dependencies = ["simcore[db,llm] @ git+https://github.com/Reece77/sim-core@v0.2.0"]
```

Start with [CLAUDE.md](CLAUDE.md), [docs/adr/README.md](docs/adr/README.md) and [docs/adoption.md](docs/adoption.md). Run `make check`.
