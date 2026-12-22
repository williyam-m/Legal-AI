"""Time entries, issued statements and payment records."""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def base_columns():
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.Column("author_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "invoices", *base_columns(),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("case_id", sa.Uuid(), sa.ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("client_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("number", sa.String(40), nullable=False),
        sa.Column("due", sa.Date(), nullable=False),
        sa.Column("total", sa.BigInteger(), nullable=False),
        sa.Column("paid", sa.BigInteger(), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True)),
        sa.Column("void_reason", sa.Text()),
        sa.UniqueConstraint("tenant_id", "number"),
        sa.CheckConstraint("total > 0 AND paid BETWEEN 0 AND total", name="balance"),
    )
    op.create_index("ix_invoices_case_date", "invoices", ["case_id", "created_at"])
    op.create_table(
        "fee_entries", *base_columns(),
        sa.Column("case_id", sa.Uuid(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), sa.ForeignKey("invoices.id", ondelete="RESTRICT")),
        sa.Column("worked", sa.Date(), nullable=False),
        sa.Column("narrative", sa.Text(), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("rate", sa.BigInteger(), nullable=False),
        sa.Column("minutes", sa.Integer()),
        sa.CheckConstraint("rate > 0 AND (minutes IS NULL OR minutes BETWEEN 0 AND 1440)", name="amount"),
    )
    op.create_index("ix_fee_entries_case", "fee_entries", ["case_id", "invoice_id"])
    op.create_index("ix_fee_entries_running", "fee_entries", ["author_id"],
                    unique=True, postgresql_where=sa.text("minutes IS NULL"))
    op.create_table(
        "invoice_payments", *base_columns(),
        sa.Column("invoice_id", sa.Uuid(), sa.ForeignKey("invoices.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("reference", sa.Text(), nullable=False),
        sa.Column("received", sa.Date(), nullable=False),
        sa.Column("reversed_at", sa.DateTime(timezone=True)),
        sa.Column("reason", sa.Text()),
        sa.UniqueConstraint("invoice_id", "request_id"),
        sa.CheckConstraint("amount > 0", name="positive"),
    )


def downgrade() -> None:
    op.drop_table("invoice_payments")
    op.drop_table("fee_entries")
    op.drop_table("invoices")
