"""Scoped assumptions, independent review, and linked improvement plans."""

from alembic import op
import sqlalchemy as sa

revision = "20261217_0033"
down_revision = "20260916_0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    if "methodological_assumptions" not in existing:
        op.create_table(
            "methodological_assumptions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("inventory_id", sa.Integer(), sa.ForeignKey("inventories.id"), nullable=False),
            sa.Column("supersedes_id", sa.Integer(), sa.ForeignKey("methodological_assumptions.id"), nullable=True),
            sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("scope_type", sa.String(30), nullable=False, server_default="Inventario"),
            sa.Column("source_id", sa.Integer(), sa.ForeignKey("emission_sources.id"), nullable=True),
            sa.Column("activity_data_id", sa.Integer(), sa.ForeignKey("activity_data.id"), nullable=True),
            sa.Column("facility_id", sa.Integer(), sa.ForeignKey("facilities.id"), nullable=True),
            sa.Column("period_start", sa.Date(), nullable=True),
            sa.Column("period_end", sa.Date(), nullable=True),
            sa.Column("title", sa.String(180), nullable=False),
            sa.Column("basis", sa.Text(), nullable=False),
            sa.Column("method_reference", sa.Text(), nullable=False, server_default=""),
            sa.Column("evidence_reference", sa.Text(), nullable=False, server_default=""),
            sa.Column("limitation", sa.Text(), nullable=False, server_default=""),
            sa.Column("uncertainty_mode", sa.String(30), nullable=False, server_default="Cuantitativa"),
            sa.Column("uncertainty_rationale", sa.Text(), nullable=False, server_default=""),
            sa.Column("agreement_mode", sa.String(40), nullable=False, server_default="No documentada"),
            sa.Column("agreement_reference", sa.Text(), nullable=False, server_default=""),
            sa.Column("agreement_date", sa.Date(), nullable=True),
            sa.Column("affects_boundary", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("affects_emissions", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("affects_factor", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("affects_uncertainty", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("recommended_impact", sa.String(20), nullable=False, server_default="Bajo"),
            sa.Column("impact_reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("impact_level", sa.String(20), nullable=False, server_default="Bajo"),
            sa.Column("impact_override_reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(40), nullable=False, server_default="Pendiente de revisión"),
            sa.Column("created_by", sa.String(180), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("reviewed_by", sa.String(180), nullable=False, server_default=""),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("review_notes", sa.Text(), nullable=False, server_default=""),
        )
        op.create_index("ix_methodological_assumptions_organization_id", "methodological_assumptions", ["organization_id"])
        op.create_index("ix_methodological_assumptions_inventory_id", "methodological_assumptions", ["inventory_id"])
        op.create_index("ix_methodological_assumptions_supersedes_id", "methodological_assumptions", ["supersedes_id"])
        op.create_index("ix_methodological_assumptions_source_id", "methodological_assumptions", ["source_id"])
        op.create_index("ix_methodological_assumptions_activity_data_id", "methodological_assumptions", ["activity_data_id"])
        op.create_index("ix_methodological_assumptions_facility_id", "methodological_assumptions", ["facility_id"])
        op.create_index("ix_methodological_assumptions_status", "methodological_assumptions", ["status"])
    existing = set(sa.inspect(bind).get_table_names())
    if "assumption_events" not in existing:
        op.create_table(
            "assumption_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("assumption_id", sa.Integer(), sa.ForeignKey("methodological_assumptions.id"), nullable=False),
            sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("actor_email", sa.String(180), nullable=False),
            sa.Column("action", sa.String(40), nullable=False),
            sa.Column("from_status", sa.String(40), nullable=False, server_default=""),
            sa.Column("to_status", sa.String(40), nullable=False, server_default=""),
            sa.Column("note", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_assumption_events_assumption_id", "assumption_events", ["assumption_id"])
        op.create_index("ix_assumption_events_organization_id", "assumption_events", ["organization_id"])
    existing = set(sa.inspect(bind).get_table_names())
    if "assumption_improvements" not in existing:
        op.create_table(
            "assumption_improvements",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("inventory_id", sa.Integer(), sa.ForeignKey("inventories.id"), nullable=False),
            sa.Column("assumption_id", sa.Integer(), sa.ForeignKey("methodological_assumptions.id"), nullable=False),
            sa.Column("action", sa.Text(), nullable=False),
            sa.Column("owner", sa.String(180), nullable=False),
            sa.Column("due_date", sa.Date(), nullable=False),
            sa.Column("evidence_target", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(30), nullable=False, server_default="Pendiente"),
            sa.Column("overdue_justification", sa.Text(), nullable=False, server_default=""),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
            sa.Column("created_by", sa.String(180), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_assumption_improvements_organization_id", "assumption_improvements", ["organization_id"])
        op.create_index("ix_assumption_improvements_inventory_id", "assumption_improvements", ["inventory_id"])
        op.create_index("ix_assumption_improvements_assumption_id", "assumption_improvements", ["assumption_id"])
        op.create_index("ix_assumption_improvements_status", "assumption_improvements", ["status"])


def downgrade() -> None:
    # The records are decision and audit history; rollback must not erase them.
    pass
