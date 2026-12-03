"""encryption at rest for sensitive fields; blind keyword index for case memory

Encrypted fields are stored as text tokens, so JSONB documents holding client data become text and
short varchar columns that now hold ciphertext are widened. Existing rows keep their plaintext until
`python -m app.core.encrypt_data` (run on every API start) encrypts them.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-28 10:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# JSONB columns whose documents are now encrypted as a whole
JSON_TO_TEXT = [
    ('calls', 'transcript'),
    ('documents', 'extracted'),
    ('drafts', 'answers'),
    ('analyses', 'inputs'),
    ('analyses', 'result'),
    ('case_memories', 'key_facts'),
    ('case_memories', 'next_steps'),
    ('case_memories', 'risks'),
]
# bounded strings that now hold ciphertext
WIDEN = [('conversations', 'last_message_preview', 200), ('memory_items', 'title', 240)]


def upgrade() -> None:
    # The keyword index can no longer be computed from (encrypted) content: it is written by the
    # application as keyed word hashes and rebuilt for existing rows by app.core.encrypt_data.
    # (Dropped first: a generated column blocks type changes of the columns it reads.)
    op.drop_index('ix_memory_items_tsv', table_name='memory_items', postgresql_using='gin')
    op.drop_column('memory_items', 'tsv')
    for table, column in JSON_TO_TEXT:
        op.execute(f'ALTER TABLE {table} ALTER COLUMN {column} TYPE text USING {column}::text')
    for table, column, _ in WIDEN:
        op.alter_column(table, column, type_=sa.Text(), existing_nullable=False)
    op.add_column('memory_items', sa.Column('tsv', postgresql.TSVECTOR(), nullable=True))
    op.create_index('ix_memory_items_tsv', 'memory_items', ['tsv'], unique=False, postgresql_using='gin')


def downgrade() -> None:
    # Only valid while the data is still plaintext (decrypt first).
    op.drop_index('ix_memory_items_tsv', table_name='memory_items', postgresql_using='gin')
    op.drop_column('memory_items', 'tsv')
    for table, column, length in WIDEN:
        op.alter_column(table, column, type_=sa.String(length=length), existing_nullable=False)
    for table, column in JSON_TO_TEXT:
        op.execute(f'ALTER TABLE {table} ALTER COLUMN {column} TYPE jsonb USING {column}::jsonb')
    op.add_column('memory_items', sa.Column(
        'tsv', postgresql.TSVECTOR(), sa.Computed("to_tsvector('english', title || ' ' || content)", persisted=True),
        nullable=False,
    ))
    op.create_index('ix_memory_items_tsv', 'memory_items', ['tsv'], unique=False, postgresql_using='gin')
