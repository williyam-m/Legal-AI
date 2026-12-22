"""Named task responsibility and explicit client document review."""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("case_tasks", sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("case_tasks", sa.Column("expected_type", sa.String(48)))
    op.create_index("ix_case_tasks_member", "case_tasks", ["tenant_id", "owner_id", "status"])
    op.create_check_constraint("task_owner", "case_tasks", "owner_id IS NULL OR assignee = 'lawyer'")
    op.create_check_constraint("task_review", "case_tasks",
                               "expected_type IS NULL OR (assignee = 'client' AND kind = 'document')")


def downgrade() -> None:
    op.drop_constraint("task_review", "case_tasks", type_="check")
    op.drop_constraint("task_owner", "case_tasks", type_="check")
    op.drop_index("ix_case_tasks_member", table_name="case_tasks")
    op.drop_column("case_tasks", "expected_type")
    op.drop_column("case_tasks", "owner_id")
