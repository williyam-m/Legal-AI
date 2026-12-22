"""Capture client consent on a particular shared draft version."""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("drafts", sa.Column("signature_requested", sa.Boolean(), nullable=False, server_default="false"))
    op.create_table(
        "draft_signatures",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("draft_id", sa.Uuid(), sa.ForeignKey("drafts.id", ondelete="SET NULL")),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("signer_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("clock_timestamp()")),
        sa.Column("record", sa.Text(), nullable=False),
        sa.UniqueConstraint("draft_id", "version"),
    )
    op.create_index("ix_draft_signatures_signer_id", "draft_signatures", ["signer_id"])
    op.create_index("ix_draft_signatures_tenant_id", "draft_signatures", ["tenant_id"])
    # Earlier editors left the share timestamp in place when creating a private revision.
    op.execute("""
        UPDATE drafts d SET shared_at = NULL
        WHERE d.shared_at IS NOT NULL AND (
            d.status = 'draft' OR
            (d.status = 'changes_requested' AND EXISTS (
                SELECT 1 FROM draft_versions v
                WHERE v.draft_id = d.id AND v.version = d.version AND v.created_at > d.shared_at
            ))
        )
    """)
    op.execute("""
        UPDATE memory_items m SET visibility = 'internal'
        FROM drafts d WHERE m.source_type = 'draft' AND m.source_id = d.id AND d.shared_at IS NULL
    """)


def downgrade() -> None:
    op.drop_table("draft_signatures")
    op.drop_column("drafts", "signature_requested")
