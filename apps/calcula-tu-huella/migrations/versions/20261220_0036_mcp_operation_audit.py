"""Persist minimal, tenant-scoped MCP operation metrics without payload content."""

from alembic import op
import sqlalchemy as sa

revision = "20261220_0036"
down_revision = "20261219_0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "mcp_operation_audits" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "mcp_operation_audits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_users.id"), nullable=False),
        sa.Column("actor_id", sa.String(255), nullable=False),
        sa.Column("tool_name", sa.String(80), nullable=False),
        sa.Column("outcome", sa.String(40), nullable=False, server_default="Completada"),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("request_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("response_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("idempotency_key_hash", sa.String(64), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    for column in ("organization_id", "user_id", "tool_name", "outcome", "created_at"):
        op.create_index(f"ix_mcp_operation_audits_{column}", "mcp_operation_audits", [column])


def downgrade() -> None:
    # Operational trail is retained on downgrade.
    pass
