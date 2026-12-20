"""Persist tenant-scoped, append-only responses to information requests."""

from alembic import op
import sqlalchemy as sa

revision = "20261220_0037"
down_revision = "20261220_0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "data_request_responses" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "data_request_responses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("request_id", sa.Integer(), sa.ForeignKey("data_requests.id"), nullable=False),
        sa.Column("evidence_id", sa.Integer(), sa.ForeignKey("evidence_documents.id"), nullable=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_users.id"), nullable=False),
        sa.Column("actor_id", sa.String(255), nullable=False),
        sa.Column("response", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    for column in ("organization_id", "request_id", "user_id", "created_at"):
        op.create_index(f"ix_data_request_responses_{column}", "data_request_responses", [column])


def downgrade() -> None:
    # Customer responses are retained on downgrade.
    pass
