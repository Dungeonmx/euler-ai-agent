from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from storage.postgresql.base import Base


class ConversacionAprobada(Base):
    """Par pregunta/respuesta de una conversación, aprobado para reutilizar.

    ``indice_mensaje`` es la posición del mensaje dentro de
    ``conversations.messages``; cada mensaje se puede aprobar una sola vez
    (``uq_conversaciones_aprobadas_conversation_indice``).

    Si se borra la conversación, la fila aprobada se conserva con
    ``conversation_id`` en ``NULL`` (``ondelete="SET NULL"``).
    """

    __tablename__ = "conversaciones_aprobadas"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "indice_mensaje",
            name="uq_conversaciones_aprobadas_conversation_indice",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    indice_mensaje: Mapped[int] = mapped_column(Integer)
    pregunta: Mapped[str] = mapped_column(Text)
    respuesta: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    def __repr__(self) -> str:
        return (
            f"<ConversacionAprobada(id={self.id}, conversation_id={self.conversation_id}, "
            f"indice_mensaje={self.indice_mensaje})>"
        )
