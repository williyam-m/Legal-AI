"""Structured intake and searchable public legal sources curated per practice."""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("engagements", sa.Column("intake", sa.Text()))
    op.create_table(
        "authorities",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("citation", sa.String(180), nullable=False),
        sa.Column("lookup_key", sa.String(400), nullable=False),
        sa.Column("title", sa.String(250), nullable=False),
        sa.Column("jurisdiction", sa.String(100), nullable=False),
        sa.Column("source_url", sa.String(1500), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.UniqueConstraint("tenant_id", "lookup_key"),
    )
    op.create_index("ix_authorities_tenant_kind", "authorities", ["tenant_id", "kind", "as_of"])
    op.execute("CREATE INDEX ix_authorities_text ON authorities USING gin "
               "(to_tsvector('simple', title || ' ' || citation || ' ' || body))")


def downgrade() -> None:
    op.drop_table("authorities")
    op.drop_column("engagements", "intake")
