"""Persist scoped MCP write keys and replay results."""

from alembic import op
import sqlalchemy as sa

revision = "20261219_0035"
down_revision = "20261211_0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "mcp_idempotency_records" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "mcp_idempotency_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_users.id"), nullable=False),
        sa.Column("actor_id", sa.String(255), nullable=False),
        sa.Column("tool_name", sa.String(80), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(40), nullable=False, server_default="En curso"),
        sa.Column("response_json", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "organization_id", "user_id", "actor_id", "tool_name", "idempotency_key",
            name="uq_mcp_idempotency_scope",
        ),
    )
    op.create_index(
        "ix_mcp_idempotency_records_organization_id",
        "mcp_idempotency_records",
        ["organization_id"],
    )
    op.create_index(
        "ix_mcp_idempotency_records_user_id",
        "mcp_idempotency_records",
        ["user_id"],
    )


def downgrade() -> None:
    # MCP write replay records are operational audit; do not erase them on downgrade.
    pass
