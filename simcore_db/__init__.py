"""Persistence helpers shared by the games (TST ADR-0004; SC-0009): one SQLite file per save,
one transaction per turn, Alembic per game, online backups, the save's write lock and inbox
rendering. sim-core owns no table: each game keeps its own models, mappers and migrations."""
