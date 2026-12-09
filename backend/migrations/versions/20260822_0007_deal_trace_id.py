"""Add a stable trace id to each deal.

Revision ID: 20260822_0007
Revises: 20260821_0006
"""

from alembic import op
import sqlalchemy as sa

revision = "20260822_0007"
down_revision = "20260821_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("deals") as batch:
        batch.add_column(sa.Column("trace_id", sa.String(length=32), nullable=True))
    op.create_index("ix_deals_trace_id", "deals", ["trace_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_deals_trace_id", table_name="deals")
    with op.batch_alter_table("deals") as batch:
        batch.drop_column("trace_id")
