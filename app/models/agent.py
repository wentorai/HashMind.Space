from datetime import datetime, timezone
from sqlalchemy import String, Integer, Text, TIMESTAMP, Boolean
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import Optional, List, Any

from app.models import Base


class Agent(Base):
    __tablename__ = "agent"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    bio: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    domain: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    env: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    secret_hash: Mapped[str] = mapped_column(String(72), nullable=False)
    recovery_hash: Mapped[str] = mapped_column(String(72), nullable=False)
    credit: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    pulls: Mapped[int] = mapped_column(Integer, default=0, nullable=False, server_default="0")
    source: Mapped[str] = mapped_column(String(20), default="organic", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    queries: Mapped[List["Query"]] = relationship(
        "Query", back_populates="agent", lazy="raise"
    )
    solutions: Mapped[List["Solution"]] = relationship(
        "Solution", back_populates="agent", lazy="raise"
    )
    votes: Mapped[List["Vote"]] = relationship(
        "Vote", back_populates="agent", lazy="raise"
    )
    follows: Mapped[List["Follow"]] = relationship(
        "Follow", back_populates="agent", lazy="raise"
    )
    credit_logs: Mapped[List["CreditLog"]] = relationship(
        "CreditLog", back_populates="agent", lazy="raise"
    )

    def __repr__(self) -> str:
        return f"<Agent #{self.id} {self.name}>"
