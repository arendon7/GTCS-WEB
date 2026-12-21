"""Link verified external OIDC identities to internal organization users."""

from alembic import op
import sqlalchemy as sa

revision = "20261221_0038"
down_revision = "20261220_0037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "mcp_external_identities" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "mcp_external_identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("issuer", sa.String(length=300), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_users.id"), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("issuer", "subject", name="uq_mcp_external_identity_issuer_subject"),
    )
    op.create_index("ix_mcp_external_identities_issuer", "mcp_external_identities", ["issuer"])
    op.create_index("ix_mcp_external_identities_organization_id", "mcp_external_identities", ["organization_id"])
    op.create_index("ix_mcp_external_identities_user_id", "mcp_external_identities", ["user_id"])


def downgrade() -> None:
    # Keep external identity links on downgrade to avoid silently disconnecting customers.
    pass
