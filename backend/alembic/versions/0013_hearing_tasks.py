"""Optional hearing links and optimistic revisions. Existing deadlines remain unchanged."""
from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("hearings", "case_tasks"):
        op.add_column(table, sa.Column("revision", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("case_tasks", sa.Column(
        "hearing_id", sa.Uuid(), sa.ForeignKey("hearings.id", ondelete="SET NULL"),
    ))
    op.create_index("ix_case_tasks_hearing", "case_tasks", ["hearing_id", "status"],
                    postgresql_where=sa.text("hearing_id IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("ix_case_tasks_hearing", table_name="case_tasks")
    op.drop_column("case_tasks", "hearing_id")
    for table in ("case_tasks", "hearings"):
        op.drop_column(table, "revision")
