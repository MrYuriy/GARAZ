"""notification_recipients: who gets an email about a new incident

Revision ID: 00010
Revises: 00009
"""

import sqlalchemy as sa
from alembic import op

revision = "00010"
down_revision = "00009"
branch_labels = None
depends_on = None

_TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "notification_recipients",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("name", sa.String(128), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", _TS, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_notification_recipients_created_at", "notification_recipients", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_notification_recipients_created_at", table_name="notification_recipients")
    op.drop_table("notification_recipients")
