"""Add immutable violation review events."""

from alembic import op
import sqlalchemy as sa


revision = "0002_violation_review_events"
down_revision = "0001_persistence_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "violation_review_events",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("violation_id", sa.String(36), nullable=False),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["violation_id"], ["safety_violations.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_violation_review_events_violation_created",
        "violation_review_events",
        ["violation_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_violation_review_events_violation_created",
        table_name="violation_review_events",
    )
    op.drop_table("violation_review_events")
