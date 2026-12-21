"""Phase 2 document metadata and rule check columns

Revision ID: 002
Revises: 001
Create Date: 2026-11-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("original_filename", sa.String(255), nullable=True))
    op.add_column("documents", sa.Column("file_hash", sa.String(64), nullable=True))
    op.add_column("documents", sa.Column("content_type", sa.String(100), nullable=True))
    op.add_column("documents", sa.Column("file_size", sa.Integer(), nullable=True))
    op.add_column("documents", sa.Column("ocr_confidence", sa.Float(), nullable=True))
    op.add_column(
        "documents",
        sa.Column(
            "rule_checks",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("documents", "rule_checks")
    op.drop_column("documents", "ocr_confidence")
    op.drop_column("documents", "file_size")
    op.drop_column("documents", "content_type")
    op.drop_column("documents", "file_hash")
    op.drop_column("documents", "original_filename")
