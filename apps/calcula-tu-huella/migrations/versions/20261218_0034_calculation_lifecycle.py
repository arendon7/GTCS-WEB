"""Retain calculation history and link assumption invalidation events."""

from alembic import op
import sqlalchemy as sa

revision = "20261218_0034"
down_revision = "20261217_0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "calculation_lifecycle_events" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "calculation_lifecycle_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("inventory_id", sa.Integer(), sa.ForeignKey("inventories.id"), nullable=False),
        sa.Column("activity_data_id", sa.Integer(), sa.ForeignKey("activity_data.id"), nullable=False),
        sa.Column("calculation_id", sa.Integer(), sa.ForeignKey("emission_calculations.id"), nullable=False),
        sa.Column("assumption_id", sa.Integer(), sa.ForeignKey("methodological_assumptions.id"), nullable=True),
        sa.Column("superseding_calculation_id", sa.Integer(), sa.ForeignKey("emission_calculations.id"), nullable=True),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("previous_status", sa.String(30), nullable=False),
        sa.Column("new_status", sa.String(30), nullable=False),
        sa.Column("actor_email", sa.String(180), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    for column in ("organization_id", "inventory_id", "activity_data_id", "calculation_id", "assumption_id", "created_at"):
        op.create_index(f"ix_calculation_lifecycle_events_{column}", "calculation_lifecycle_events", [column])


def downgrade() -> None:
    # Lifecycle entries are audit history; do not erase them during downgrade.
    pass
