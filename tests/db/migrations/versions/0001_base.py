"""save_meta with the current turn."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "save_meta",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("current_turn", sa.Integer),
    )
    op.execute("INSERT INTO save_meta (id, current_turn) VALUES (1, 0)")


def downgrade() -> None:
    op.drop_table("save_meta")
