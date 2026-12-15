"""create_conversaciones_aprobadas_table

Revision ID: 3bfca126d5f0
Revises: 27fd7c3e35ab
Create Date: 2026-12-15 15:58:43.155532

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3bfca126d5f0'
down_revision: Union[str, Sequence[str], None] = '27fd7c3e35ab'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "conversaciones_aprobadas",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("indice_mensaje", sa.Integer(), nullable=False),
        sa.Column("pregunta", sa.Text(), nullable=False),
        sa.Column("respuesta", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint(
            "conversation_id",
            "indice_mensaje",
            name="uq_conversaciones_aprobadas_conversation_indice",
        ),
    )
    op.create_index(
        op.f("ix_conversaciones_aprobadas_created_at"),
        "conversaciones_aprobadas",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_conversaciones_aprobadas_created_at"),
        table_name="conversaciones_aprobadas",
    )
    op.drop_table("conversaciones_aprobadas")
