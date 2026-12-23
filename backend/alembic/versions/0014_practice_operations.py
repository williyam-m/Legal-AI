"""Contract register, shared templates, case workflows, dispatch and file organization."""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def _identity():
    return (
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
    )


def _case():
    return sa.Column("case_id", sa.Uuid, sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)


def upgrade():
    op.create_table("contracts", *_identity(), _case(),
                    sa.Column("stage", sa.String(16), nullable=False),
                    sa.Column("revision", sa.Integer, nullable=False),
                    sa.Column("details", sa.Text, nullable=False),
                    sa.Column("history", sa.Text, nullable=False),
                    sa.Column("notice_on", sa.Date),
                    sa.Column("notified_at", sa.DateTime(timezone=True)),
                    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_contracts_case", "contracts", ["case_id"])
    op.create_index("ix_contracts_notice", "contracts", ["notice_on", "stage"])
    op.create_table("practice_templates", *_identity(),
                    sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("author_id", sa.Uuid, sa.ForeignKey("users.id", ondelete="SET NULL")),
                    sa.Column("kind", sa.String(16), nullable=False),
                    sa.Column("content", sa.Text, nullable=False))
    op.create_index("ix_practice_templates_scope", "practice_templates", ["tenant_id", "kind"])
    op.create_table("workflow_runs", *_identity(), _case(),
                    sa.Column("contract_id", sa.Uuid, sa.ForeignKey("contracts.id", ondelete="CASCADE")),
                    sa.Column("request_id", sa.Uuid, nullable=False),
                    sa.Column("record", sa.Text, nullable=False),
                    sa.UniqueConstraint("case_id", "request_id"))
    op.create_index("ix_runs_contract", "workflow_runs", ["contract_id"])
    op.create_table("dispatches", *_identity(), _case(),
                    sa.Column("status", sa.String(16), nullable=False),
                    sa.Column("revision", sa.Integer, nullable=False),
                    sa.Column("record", sa.Text, nullable=False),
                    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_dispatches_case", "dispatches", ["case_id"])
    op.add_column("documents", sa.Column("workspace", sa.Text))
    op.add_column("cases", sa.Column("watch_cnr", sa.String(16)))
    op.add_column("cases", sa.Column("feed_checked", sa.DateTime(timezone=True)))
    op.add_column("cases", sa.Column("feed_failed", sa.Boolean, server_default="false", nullable=False))
    op.create_index("ix_cases_watch", "cases", ["feed_checked"], postgresql_where=sa.text("watch_cnr IS NOT NULL"))


def downgrade():
    op.drop_index("ix_cases_watch", table_name="cases")
    for name in ("feed_failed", "feed_checked", "watch_cnr"):
        op.drop_column("cases", name)
    op.drop_column("documents", "workspace")
    for table in ("dispatches", "workflow_runs", "practice_templates", "contracts"):
        op.drop_table(table)
