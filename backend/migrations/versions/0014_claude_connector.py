"""The administrator's Claude app: connector sessions and one-time codes.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-28 12:30:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sessions", sa.Column("kind", sa.String(10), server_default="app", nullable=False)
    )
    op.create_check_constraint("ck_sessions_kind", "sessions", "kind in ('app','connector')")
    op.create_table(
        "connector_codes",
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("redirect_uri", sa.String(255), nullable=False),
        sa.Column("code_challenge", sa.String(128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["session_id"], ["sessions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("code_hash"),
    )


def downgrade() -> None:
    op.drop_table("connector_codes")
    # without the column a connector session would pass for an ordinary one
    op.execute("DELETE FROM sessions WHERE kind = 'connector'")
    op.drop_constraint("ck_sessions_kind", "sessions")
    op.drop_column("sessions", "kind")
