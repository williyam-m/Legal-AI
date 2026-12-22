"""Index client and practice task lists by status and deadline."""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_case_tasks_client_status_due", "case_tasks", ["client_id", "assignee", "status", "due_at"])
    op.create_index("ix_case_tasks_tenant_status_due", "case_tasks", ["tenant_id", "status", "due_at"])


def downgrade() -> None:
    op.drop_index("ix_case_tasks_tenant_status_due", table_name="case_tasks")
    op.drop_index("ix_case_tasks_client_status_due", table_name="case_tasks")
