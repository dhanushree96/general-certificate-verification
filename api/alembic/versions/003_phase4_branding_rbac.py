"""Phase 4 tenant branding fields and RBAC roles

Revision ID: 003
Revises: 002
Create Date: 2026-12-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("display_name", sa.String(255), nullable=True))
    op.add_column("tenants", sa.Column("primary_color", sa.String(7), nullable=True))
    op.add_column("tenants", sa.Column("accent_color", sa.String(7), nullable=True))
    op.add_column("tenants", sa.Column("support_email", sa.String(255), nullable=True))
    op.add_column("tenants", sa.Column("footer_text", sa.String(512), nullable=True))

    # Backfill branding defaults from existing tenant name and brand_color
    op.execute(
        """
        UPDATE tenants
        SET display_name = COALESCE(display_name, name),
            primary_color = COALESCE(primary_color, brand_color),
            accent_color = COALESCE(accent_color, brand_color)
        """
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            for role_name in ("platform_admin", "issuer", "auditor", "viewer"):
                op.execute(f"ALTER TYPE userrole ADD VALUE IF NOT EXISTS '{role_name}'")


def downgrade() -> None:
    op.drop_column("tenants", "footer_text")
    op.drop_column("tenants", "support_email")
    op.drop_column("tenants", "accent_color")
    op.drop_column("tenants", "primary_color")
    op.drop_column("tenants", "display_name")
