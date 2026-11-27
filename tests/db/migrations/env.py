"""A minimal Alembic environment for simcore_db's tests: the connection comes from the
Migrator (config.attributes["connection"]), as in both games."""

from alembic import context

connection = context.config.attributes["connection"]
context.configure(connection=connection, target_metadata=None)
with context.begin_transaction():
    context.run_migrations()
