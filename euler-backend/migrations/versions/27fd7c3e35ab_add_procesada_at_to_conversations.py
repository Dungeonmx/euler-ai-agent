"""add_procesada_at_to_conversations

Revision ID: 27fd7c3e35ab
Revises: d1a2b3c4e5f6
Create Date: 2026-12-15 15:58:42.842307

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '27fd7c3e35ab'
down_revision: Union[str, Sequence[str], None] = 'd1a2b3c4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("procesada_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        op.f("ix_conversations_procesada_at"), "conversations", ["procesada_at"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_conversations_procesada_at"), table_name="conversations")
    op.drop_column("conversations", "procesada_at")
