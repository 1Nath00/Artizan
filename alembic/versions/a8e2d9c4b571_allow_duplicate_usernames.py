"""Permite que varios usuarios compartan un nombre de usuario.

Revision ID: a8e2d9c4b571
Revises: 9a1b2c3d4e5f
"""

from typing import Sequence, Union

from alembic import op


revision: str = "a8e2d9c4b571"
down_revision: Union[str, Sequence[str], None] = "9a1b2c3d4e5f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_users_username", table_name="users")
    op.create_index("ix_users_username", "users", ["username"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_users_username", table_name="users")
    op.create_index("ix_users_username", "users", ["username"], unique=True)
