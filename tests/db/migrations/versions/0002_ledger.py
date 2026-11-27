"""A ledger table."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_table(
        "ledger_line",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("account", sa.String),
        sa.Column("amount", sa.Integer),
    )


def downgrade() -> None:
    op.drop_table("ledger_line")
