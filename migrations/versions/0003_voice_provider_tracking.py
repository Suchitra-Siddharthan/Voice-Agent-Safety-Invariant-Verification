"""Track provider webhook connections and received-call activity."""

from alembic import op
import sqlalchemy as sa


revision = "0003_voice_provider_tracking"
down_revision = "0002_violation_review_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Batch mode supports the same additive schema change on SQLite test databases
    # and MySQL deployments.
    with op.batch_alter_table("conversations") as batch:
        batch.add_column(sa.Column("voice_provider", sa.String(length=20), nullable=True))
        batch.add_column(sa.Column("voice_call_id", sa.String(length=96), nullable=True))
        batch.create_unique_constraint(
            "uq_conversations_provider_call", ["voice_provider", "voice_call_id"]
        )
        batch.create_index(
            "ix_conversations_provider_received", ["voice_provider", "received_at"]
        )


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.drop_index("ix_conversations_provider_received")
        batch.drop_constraint("uq_conversations_provider_call", type_="unique")
        batch.drop_column("voice_call_id")
        batch.drop_column("voice_provider")
